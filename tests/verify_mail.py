"""
Tests for SMTP deadline / validity / renewal emails and immediate Submitted notices.

Covers official deadlines, 2-day and due-today milestones, role schedules,
dry-run safety, de-duplication, and event-driven submission mail after status
commit. Isolated temporary database only. SMTP is mocked; CSCD_DISABLE_EMAIL=yes
by default so nothing is really sent.
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import timedelta
from unittest.mock import MagicMock, patch

_TEMP_DIR = tempfile.mkdtemp(prefix='cscd-verify-mail-')
_TEMP_DB = os.path.join(_TEMP_DIR, 'mail.db')
_TEMP_UPLOADS = os.path.join(_TEMP_DIR, 'uploads')
os.makedirs(_TEMP_UPLOADS, exist_ok=True)
os.environ['CSCD_DATABASE_PATH'] = _TEMP_DB
os.environ['CSCD_UPLOAD_FOLDER'] = _TEMP_UPLOADS
os.environ['CSCD_TODAY'] = '2026-11-18'
os.environ['CSCD_DISABLE_SCHEDULER'] = 'yes'
os.environ['CSCD_DISABLE_EMAIL'] = 'yes'

from database import init_db
from seed import populate_sample_data
import mail
from assignees import set_assignees, ensure_assignee_schema
from notifications import app_today
from catalog import ensure_catalog_authorities

TODAY = app_today()


def _conn():
    conn = sqlite3.connect(_TEMP_DB)
    conn.row_factory = sqlite3.Row
    return conn


def _iso(d):
    return d.isoformat()


class MailCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        populate_sample_data(_TEMP_DB, _TEMP_UPLOADS)
        conn = _conn()
        ensure_catalog_authorities(conn)
        ensure_assignee_schema(conn)
        # Point approval 2 (AAI height) at a validity date 10 days out; assign two executives.
        aai = conn.execute("SELECT id FROM authorities WHERE code = 'AAI'").fetchone()
        conn.execute(
            "UPDATE approvals SET approval_type = 'NOC for Height Clearance', authority_id = ?, "
            "authority_name = 'AAI', validity_expiry_date = ?, renewal_due_date = NULL, "
            "current_status = 'Approved', renewal_required = 1 WHERE id = 2",
            (aai['id'], _iso(TODAY + timedelta(days=10))))
        set_assignees(conn, 2, [3, 4], assigned_by_name='Test')
        conn.execute("UPDATE users SET email = 'exec1@example.com' WHERE id = 3")
        conn.execute("UPDATE users SET email = 'exec2@example.com' WHERE id = 4")
        # Each Legal Manager needs a distinct address (UNIQUE email).
        managers = conn.execute(
            "SELECT id FROM users WHERE role = 'Legal Manager' ORDER BY id").fetchall()
        for i, row in enumerate(managers):
            conn.execute("UPDATE users SET email = ? WHERE id = ?",
                         (f'manager{i + 1}@example.com', row['id']))
        conn.commit()
        conn.close()

    def setUp(self):
        os.environ['CSCD_DISABLE_EMAIL'] = 'yes'
        os.environ['EMAIL'] = 'sender@example.com'
        os.environ['PASSWORD'] = 'test-app-password'
        conn = _conn()
        mail.ensure_mail_schema(conn)
        conn.execute('DELETE FROM email_dispatches')
        conn.commit()
        conn.close()

    def tearDown(self):
        os.environ['CSCD_DISABLE_EMAIL'] = 'yes'

    def test_01_executives_at_10_days_managers_skip_10(self):
        conn = _conn()
        planned = mail.plan_deadline_emails(conn, TODAY)
        for_a2 = [p for p in planned if p['approval_id'] == 2]
        self.assertTrue(for_a2)
        roles = {(p['recipient_role'], p['milestone']) for p in for_a2}
        self.assertIn(('Legal Executive', '10_DAYS'), roles)
        # Managers only get critical windows (7/3/1 + overdue), not 10 days
        self.assertNotIn(('Legal Manager', '10_DAYS'), roles)
        self.assertFalse(any(p['recipient_role'] == 'Legal Manager' for p in for_a2))
        exec_emails = {p['recipient_email'] for p in for_a2 if p['recipient_role'] == 'Legal Executive'}
        self.assertEqual(exec_emails, {'exec1@example.com', 'exec2@example.com'})
        conn.close()

    def test_02_exec_full_schedule_manager_critical_only(self):
        conn = _conn()
        conn.execute("UPDATE approvals SET validity_expiry_date = ? WHERE id = 2",
                     (_iso(TODAY + timedelta(days=15)),))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        milestones = {p['milestone'] for p in planned if p['approval_id'] == 2}
        self.assertEqual(milestones, {'15_DAYS'})
        # Managers are NOT emailed at 15 days
        self.assertFalse(any(p['recipient_role'] == 'Legal Manager' for p in planned if p['approval_id'] == 2))
        conn.execute("UPDATE approvals SET validity_expiry_date = ? WHERE id = 2",
                     (_iso(TODAY + timedelta(days=3)),))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        roles = {(p['recipient_role'], p['milestone']) for p in planned if p['approval_id'] == 2}
        self.assertIn(('Legal Executive', '3_DAYS'), roles)
        self.assertIn(('Legal Manager', '3_DAYS'), roles)
        # restore 10-day fixture for other tests
        conn.execute("UPDATE approvals SET validity_expiry_date = ? WHERE id = 2",
                     (_iso(TODAY + timedelta(days=10)),))
        conn.commit()
        conn.close()

    def test_03_non_canonical_types_are_skipped(self):
        conn = _conn()
        conn.execute("UPDATE approvals SET approval_type = 'Legacy Non-Canonical Feasibility', "
                     "validity_expiry_date = ? WHERE id = 8", (_iso(TODAY + timedelta(days=7)),))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        self.assertFalse(any(p['approval_id'] == 8 for p in planned))
        conn.close()

    def test_04_send_records_dispatch(self):
        os.environ['CSCD_DISABLE_EMAIL'] = 'no'
        conn = _conn()
        with patch.object(mail.smtplib, 'SMTP') as SMTP:
            server = MagicMock()
            SMTP.return_value.__enter__.return_value = server
            result = mail.send_deadline_emails(conn, today=TODAY, trigger='test')
            conn.commit()
            self.assertGreater(result['sent'], 0)
            self.assertTrue(server.send_message.called)
        again = mail.send_deadline_emails(conn, today=TODAY, trigger='test')
        self.assertEqual(again['sent'], 0)
        self.assertGreater(again['skipped'], 0)
        conn.close()

    def test_05_expected_approval_date_gone_from_create_ui(self):
        root = os.path.dirname(os.path.abspath(__file__))
        # Supports both the flat layout and client/server layout.
        candidates = [
            os.path.join(root, 'static', 'js', 'app.js'),
            os.path.join(root, 'client', 'static', 'js', 'app.js'),
            os.path.join(root, '..', 'client', 'static', 'js', 'app.js'),
        ]
        path = next((p for p in candidates if os.path.isfile(p)), None)
        self.assertIsNotNone(path, 'app.js not found')
        with open(path, encoding='utf-8') as handle:
            js = handle.read()
        self.assertNotIn('Expected Approval', js)
        self.assertIn('Validity Expiry Date', js)
        self.assertIn('multi-assignee-list', js)
        self.assertIn('AuthorityMark', js)
        self.assertIn('AuthorityLabel', js)
        self.assertIn('AUTHORITY_LOGO_FILES', js)
        self.assertIn('NOC for Height Clearance', js)
        self.assertNotIn('Code / Ref #', js)

    def test_06_renewal_due_date_uses_same_schedule(self):
        conn = _conn()
        conn.execute(
            "UPDATE approvals SET validity_expiry_date = NULL, renewal_due_date = ?, "
            "renewal_required = 1 WHERE id = 2",
            (_iso(TODAY + timedelta(days=10)),))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        for_a2 = [p for p in planned if p['approval_id'] == 2]
        self.assertTrue(all(p['reminder_type'] == 'RENEWAL_DUE' for p in for_a2))
        roles = {(p['recipient_role'], p['milestone']) for p in for_a2}
        self.assertIn(('Legal Executive', '10_DAYS'), roles)
        self.assertNotIn(('Legal Manager', '10_DAYS'), roles)
        # Manager critical window on renewal (7 days)
        conn.execute("UPDATE approvals SET renewal_due_date = ? WHERE id = 2",
                     (_iso(TODAY + timedelta(days=7)),))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        roles = {(p['recipient_role'], p['milestone']) for p in planned if p['approval_id'] == 2}
        self.assertIn(('Legal Executive', '7_DAYS'), roles)
        self.assertIn(('Legal Manager', '7_DAYS'), roles)
        # restore validity fixture
        conn.execute(
            "UPDATE approvals SET validity_expiry_date = ?, renewal_due_date = NULL WHERE id = 2",
            (_iso(TODAY + timedelta(days=10)),))
        conn.commit()
        conn.close()

    def test_10_overdue_emails_both_roles_once(self):
        conn = _conn()
        conn.execute("UPDATE approvals SET validity_expiry_date = ? WHERE id = 2",
                     (_iso(TODAY - timedelta(days=2)),))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        for_a2 = [p for p in planned if p['approval_id'] == 2]
        roles = {(p['recipient_role'], p['milestone']) for p in for_a2}
        self.assertIn(('Legal Executive', 'PASSED'), roles)
        self.assertIn(('Legal Manager', 'PASSED'), roles)
        self.assertTrue(all(p['milestone'] == 'PASSED' for p in for_a2))
        self.assertTrue(all('expired' in p['subject'].lower() or 'overdue' in p['subject'].lower()
                            for p in for_a2))
        # restore 10-day fixture
        conn.execute("UPDATE approvals SET validity_expiry_date = ? WHERE id = 2",
                     (_iso(TODAY + timedelta(days=10)),))
        conn.commit()
        conn.close()

    def test_11_two_day_validity_both_roles(self):
        """Executives and managers both receive the new 2-day validity window."""
        conn = _conn()
        conn.execute(
            "UPDATE approvals SET validity_expiry_date = ?, renewal_due_date = NULL, "
            "official_deadline = NULL, current_status = 'Approved' WHERE id = 2",
            (_iso(TODAY + timedelta(days=2)),))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        for_a2 = [p for p in planned if p['approval_id'] == 2]
        roles = {(p['recipient_role'], p['milestone'], p['reminder_type']) for p in for_a2}
        self.assertIn(('Legal Executive', '2_DAYS', 'VALIDITY_EXPIRY'), roles)
        self.assertIn(('Legal Manager', '2_DAYS', 'VALIDITY_EXPIRY'), roles)
        self.assertTrue(all(p['milestone'] == '2_DAYS' for p in for_a2))
        conn.execute("UPDATE approvals SET validity_expiry_date = ? WHERE id = 2",
                     (_iso(TODAY + timedelta(days=10)),))
        conn.commit()
        conn.close()

    def test_12_due_today_validity_and_renewal(self):
        """Day-0 (DUE_TODAY) fires for validity and renewal for both roles."""
        conn = _conn()
        conn.execute(
            "UPDATE approvals SET validity_expiry_date = ?, renewal_due_date = ?, "
            "official_deadline = NULL, current_status = 'Approved', renewal_required = 1 WHERE id = 2",
            (_iso(TODAY), _iso(TODAY)))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        for_a2 = [p for p in planned if p['approval_id'] == 2]
        keys = {(p['recipient_role'], p['reminder_type'], p['milestone']) for p in for_a2}
        self.assertIn(('Legal Executive', 'VALIDITY_EXPIRY', 'DUE_TODAY'), keys)
        self.assertIn(('Legal Manager', 'VALIDITY_EXPIRY', 'DUE_TODAY'), keys)
        self.assertIn(('Legal Executive', 'RENEWAL_DUE', 'DUE_TODAY'), keys)
        self.assertIn(('Legal Manager', 'RENEWAL_DUE', 'DUE_TODAY'), keys)
        self.assertTrue(any('today' in p['subject'].lower() for p in for_a2))
        conn.execute(
            "UPDATE approvals SET validity_expiry_date = ?, renewal_due_date = NULL WHERE id = 2",
            (_iso(TODAY + timedelta(days=10)),))
        conn.commit()
        conn.close()

    def test_13_official_deadline_emails_open_approvals_only(self):
        """SMTP includes official_deadline only while the application is unfiled."""
        conn = _conn()
        conn.execute(
            "UPDATE approvals SET current_status = 'Submitted', official_deadline = ?, "
            "validity_expiry_date = NULL, renewal_due_date = NULL WHERE id = 2",
            (_iso(TODAY + timedelta(days=2)),))
        conn.commit()
        self.assertEqual([p for p in mail.plan_deadline_emails(conn, TODAY) if p['approval_id'] == 2], [])
        conn.execute("UPDATE approvals SET current_status = 'Ready for Submission' WHERE id = 2")
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        for_a2 = [p for p in planned if p['approval_id'] == 2]
        self.assertTrue(for_a2)
        self.assertTrue(all(p['reminder_type'] == 'DUE_DATE' for p in for_a2))
        roles = {(p['recipient_role'], p['milestone']) for p in for_a2}
        self.assertIn(('Legal Executive', '2_DAYS'), roles)
        self.assertIn(('Legal Manager', '2_DAYS'), roles)

        # Due today on the official deadline
        conn.execute("UPDATE approvals SET official_deadline = ? WHERE id = 2", (_iso(TODAY),))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        for_a2 = [p for p in planned if p['approval_id'] == 2]
        self.assertTrue(all(p['milestone'] == 'DUE_TODAY' for p in for_a2))
        self.assertTrue(any('deadline' in p['subject'].lower() for p in for_a2))

        # Closed / Approved: no official-deadline emails
        conn.execute(
            "UPDATE approvals SET current_status = 'Approved', official_deadline = ?, "
            "validity_expiry_date = ? WHERE id = 2",
            (_iso(TODAY), _iso(TODAY + timedelta(days=10))))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        for_a2 = [p for p in planned if p['approval_id'] == 2]
        self.assertFalse(any(p['reminder_type'] == 'DUE_DATE' for p in for_a2))
        # validity 10-day fixture restored above for other tests
        conn.close()

    def test_14_open_cscd_deep_link_and_urgent_is_red(self):
        """HTML alerts include an Open Legal Approvals deep link; urgent/due-today use red."""
        from notifications import VALIDITY_EXPIRY, DUE_DATE
        urgent = mail._alert_meta(2, VALIDITY_EXPIRY)
        due_today = mail._alert_meta(0, DUE_DATE)
        self.assertEqual(urgent['badge_bg'], '#e11d48')
        self.assertEqual(due_today['badge_bg'], '#e11d48')
        self.assertEqual(urgent['level'], 'URGENT')

        os.environ['CSCD_PUBLIC_URL'] = 'http://cscd.example.test'
        self.assertEqual(mail.approval_deep_link(44), 'http://cscd.example.test/#/approval/44')

        conn = _conn()
        conn.execute(
            "UPDATE approvals SET validity_expiry_date = ?, renewal_due_date = NULL, "
            "official_deadline = NULL, current_status = 'Approved' WHERE id = 2",
            (_iso(TODAY + timedelta(days=2)),))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        for_a2 = [p for p in planned if p['approval_id'] == 2]
        self.assertTrue(for_a2)
        sample = for_a2[0]
        self.assertIn('#/approval/2', sample['body'])
        self.assertIn('Open Legal Approvals', sample['body'])
        self.assertIn('href="http://cscd.example.test/#/approval/2"', sample['html_body'])
        self.assertIn('Open Legal Approvals', sample['html_body'])
        self.assertTrue(sample['subject'].startswith('Legal Approvals · '))
        self.assertNotIn('[CSCD ALERT]', sample['subject'])
        self.assertNotIn('Legal Approval Alert', sample['subject'])
        self.assertNotIn('Legal Approval Alert', sample['html_body'])
        self.assertNotIn('To:', sample['body'])
        self.assertNotIn('To:', sample['html_body'])
        self.assertIn('display:none', sample['html_body'])
        self.assertLessEqual(len(sample['subject']), 90)
        self.assertEqual(sample['html_body'].lower().count('in 2 days'), 0)
        self.assertEqual(sample['body'].lower().count('in 2 days'), 0)
        conn.execute("UPDATE approvals SET validity_expiry_date = ? WHERE id = 2",
                     (_iso(TODAY + timedelta(days=10)),))
        conn.commit()
        conn.close()
        os.environ.pop('CSCD_PUBLIC_URL', None)

    def test_15_tomorrow_is_not_repeated_in_the_email_body(self):
        """Inbox subject may say tomorrow once; the body uses the date only."""
        conn = _conn()
        conn.execute(
            "UPDATE approvals SET validity_expiry_date = ?, renewal_due_date = NULL, "
            "official_deadline = NULL, current_status = 'Approved' WHERE id = 2",
            (_iso(TODAY + timedelta(days=1)),))
        conn.commit()
        planned = mail.plan_deadline_emails(conn, TODAY)
        for_a2 = [p for p in planned if p['approval_id'] == 2]
        self.assertTrue(for_a2)
        sample = for_a2[0]
        self.assertEqual(sample['subject'].lower().count('tomorrow'), 1)
        self.assertEqual(sample['html_body'].lower().count('tomorrow'), 0)
        self.assertEqual(sample['body'].lower().count('tomorrow'), 0)
        self.assertIn('Validity expires', sample['html_body'])
        self.assertIn('Expires on', sample['html_body'])
        conn.execute("UPDATE approvals SET validity_expiry_date = ? WHERE id = 2",
                     (_iso(TODAY + timedelta(days=10)),))
        conn.commit()
        conn.close()

    def test_07_dry_run_lists_planned_emails_without_sending_or_recording(self):
        os.environ['CSCD_DISABLE_EMAIL'] = 'no'
        os.environ['EMAIL'] = 'sender@example.com'
        os.environ['PASSWORD'] = 'test-app-password'
        conn = _conn()
        before = conn.execute('SELECT COUNT(*) AS c FROM email_dispatches').fetchone()['c']
        with patch.object(mail.smtplib, 'SMTP') as SMTP:
            result = mail.send_deadline_emails(conn, today=TODAY, trigger='dry-run-test', dry_run=True)
            conn.commit()
            self.assertTrue(result['dry_run'])
            self.assertFalse(result['disabled'])
            self.assertGreater(result['planned'], 0)
            self.assertGreater(result['sent'], 0)
            self.assertTrue(result['emails'])
            self.assertTrue(all(e.get('approval_code') for e in result['emails']))
            self.assertTrue(all(e.get('recipient_email') for e in result['emails']))
            self.assertTrue(all(e.get('reminder_type') for e in result['emails']))
            self.assertTrue(all(e.get('target_date') for e in result['emails']))
            self.assertTrue(all(e.get('status') == 'dry_run' for e in result['emails']
                                if e.get('status') != 'already_sent'))
            self.assertFalse(SMTP.called)
        after = conn.execute('SELECT COUNT(*) AS c FROM email_dispatches').fetchone()['c']
        self.assertEqual(after, before)
        conn.close()

    def test_08_dry_run_lists_emails_even_when_smtp_disabled(self):
        os.environ['CSCD_DISABLE_EMAIL'] = 'yes'
        conn = _conn()
        before = conn.execute('SELECT COUNT(*) AS c FROM email_dispatches').fetchone()['c']
        result = mail.send_deadline_emails(conn, today=TODAY, trigger='dry-run-disabled', dry_run=True)
        conn.commit()
        self.assertTrue(result['dry_run'])
        self.assertTrue(result['disabled'])
        self.assertGreater(result['planned'], 0)
        self.assertTrue(result['emails'])
        self.assertTrue(any(e.get('status') == 'dry_run_disabled' for e in result['emails']))
        after = conn.execute('SELECT COUNT(*) AS c FROM email_dispatches').fetchone()['c']
        self.assertEqual(after, before)
        conn.close()

    def test_09_notification_check_dry_run_includes_email_plan(self):
        from notifications import run_notification_check
        os.environ['CSCD_DISABLE_EMAIL'] = 'yes'
        conn = _conn()
        before = conn.execute('SELECT COUNT(*) AS c FROM email_dispatches').fetchone()['c']
        runs_before = conn.execute('SELECT COUNT(*) AS c FROM notification_runs').fetchone()['c']
        result = run_notification_check(conn, today=TODAY, trigger='test-dry-run', dry_run=True)
        conn.commit()
        self.assertTrue(result['dry_run'])
        self.assertIsInstance(result.get('emails'), dict)
        self.assertIn('emails', result['emails'])
        self.assertGreater(result['emails']['planned'], 0)
        sample = result['emails']['emails'][0]
        self.assertTrue(sample.get('approval_code'))
        self.assertTrue(sample.get('recipient_email'))
        self.assertTrue(sample.get('reminder_type'))
        self.assertTrue(sample.get('target_date'))
        after = conn.execute('SELECT COUNT(*) AS c FROM email_dispatches').fetchone()['c']
        runs_after = conn.execute('SELECT COUNT(*) AS c FROM notification_runs').fetchone()['c']
        self.assertEqual(after, before)
        self.assertEqual(runs_after, runs_before)
        conn.close()

    def _prepare_submitted(self, conn, approval_id=6, status='Submitted',
                           approval_type='Consent for Establishment (Expansion)',
                           submission_date=None):
        """Canonical TSPCB filing used for Submitted-notice tests (seed approval 6)."""
        submitted = submission_date or TODAY.isoformat()
        tspcb = conn.execute("SELECT id FROM authorities WHERE code = 'TSPCB'").fetchone()
        conn.execute(
            "UPDATE approvals SET approval_type = ?, authority_id = ?, authority_name = 'TSPCB', "
            "current_status = ?, submission_date = ?, official_deadline = NULL, "
            "validity_expiry_date = NULL, renewal_due_date = NULL WHERE id = ?",
            (approval_type, tspcb['id'], status, submitted, approval_id))
        set_assignees(conn, approval_id, [3, 4], assigned_by_name='Test')
        conn.commit()
        return submitted

    def test_20_plan_submission_emails_assignees_and_managers_not_other_execs(self):
        """Assignees + Legal Managers receive the notice; unassigned executives do not."""
        conn = _conn()
        submitted = self._prepare_submitted(conn)
        planned = mail.plan_submission_emails(conn, 6)
        self.assertTrue(planned)
        self.assertTrue(all(p['reminder_type'] == mail.SUBMISSION for p in planned))
        self.assertTrue(all(p['milestone'] == mail.ON_SUBMIT for p in planned))
        self.assertTrue(all(p['target_date'] == submitted for p in planned))
        roles = {p['recipient_role'] for p in planned}
        self.assertEqual(roles, {'Legal Executive', 'Legal Manager'})
        exec_emails = {p['recipient_email'] for p in planned if p['recipient_role'] == 'Legal Executive'}
        self.assertEqual(exec_emails, {'exec1@example.com', 'exec2@example.com'})
        # Every active Legal Manager with an address is included (unrestricted).
        manager_ids = {r['id'] for r in conn.execute(
            "SELECT id FROM users WHERE role = 'Legal Manager' AND (active IS NULL OR active = 1) "
            "AND email IS NOT NULL AND TRIM(email) != ''")}
        planned_mgr = {p['recipient_user_id'] for p in planned if p['recipient_role'] == 'Legal Manager'}
        self.assertEqual(planned_mgr, manager_ids)
        # An executive who is not an assignee is not emailed.
        other_execs = conn.execute(
            "SELECT id FROM users WHERE role = 'Legal Executive' AND id NOT IN (3, 4)").fetchall()
        planned_ids = {p['recipient_user_id'] for p in planned}
        for row in other_execs:
            self.assertNotIn(row['id'], planned_ids)
        # Recipients are unique (assignee who is also a manager is not listed twice).
        self.assertEqual(len(planned_ids), len(planned))
        conn.close()

    def test_21_submission_email_includes_project_approval_authority_and_date(self):
        conn = _conn()
        submitted = self._prepare_submitted(conn, submission_date='2026-11-18')
        planned = mail.plan_submission_emails(conn, 6)
        self.assertTrue(planned)
        project = conn.execute(
            "SELECT p.name FROM approvals a JOIN projects p ON p.id = a.project_id WHERE a.id = 6"
        ).fetchone()['name']
        for item in planned:
            blob = item['body'] + '\n' + item['html_body'] + '\n' + item['subject']
            self.assertIn(project, blob)
            self.assertIn('Consent for Establishment (Expansion)', blob)
            self.assertIn('TSPCB', blob)
            self.assertIn('18/11/2026', item['body'])
            self.assertIn('18/11/2026', item['html_body'])
            self.assertIn('Submitted on', item['body'])
            self.assertIn('Submitted on', item['html_body'])
            self.assertTrue(item['subject'].startswith('Legal Approvals · Submitted'))
            self.assertNotIn('Legal Approval Alert', item['subject'])
            self.assertNotIn('Legal Approval Alert', item['html_body'])
            self.assertNotIn('To:', item['body'])
            self.assertNotIn('To:', item['html_body'])
            self.assertIn('display:none', item['html_body'])
            self.assertLessEqual(len(item['subject']), 80)
            self.assertEqual(item['submission_date'], submitted)
            self.assertEqual(item['approval_type'], 'Consent for Establishment (Expansion)')
            self.assertEqual(item['authority_name'], 'TSPCB')
            self.assertEqual(item['project_name'], project)
        conn.close()

    def test_22_submission_not_in_deadline_plan(self):
        """The deadline scheduler never emits SUBMISSION items."""
        conn = _conn()
        self._prepare_submitted(conn)
        deadline_plan = mail.plan_deadline_emails(conn, TODAY)
        self.assertFalse(any(p['reminder_type'] == mail.SUBMISSION for p in deadline_plan))
        self.assertFalse(any(p.get('milestone') == mail.ON_SUBMIT for p in deadline_plan))
        # A Submitted approval with no deadline/validity/renewal dates is absent from the scheduler.
        self.assertFalse(any(p['approval_id'] == 6 for p in deadline_plan))
        conn.close()

    def test_23_notify_submission_records_and_dedupes_with_smtp_mocked(self):
        os.environ['CSCD_DISABLE_EMAIL'] = 'no'
        conn = _conn()
        self._prepare_submitted(conn)
        with patch.object(mail.smtplib, 'SMTP') as SMTP:
            server = MagicMock()
            SMTP.return_value.__enter__.return_value = server
            result = mail.notify_submission(conn, 6, trigger='test')
            conn.commit()
            self.assertGreater(result['sent'], 0)
            self.assertEqual(result['failed'], 0)
            self.assertTrue(server.send_message.called)
            self.assertEqual(server.send_message.call_count, result['sent'])
        rows = conn.execute(
            "SELECT reminder_type, milestone, status FROM email_dispatches WHERE approval_id = 6"
        ).fetchall()
        self.assertTrue(rows)
        self.assertTrue(all(r['reminder_type'] == 'SUBMISSION' for r in rows))
        self.assertTrue(all(r['milestone'] == 'ON_SUBMIT' for r in rows))
        self.assertTrue(all(r['status'] == 'sent' for r in rows))
        sent_first = result['sent']
        with patch.object(mail.smtplib, 'SMTP') as SMTP:
            again = mail.notify_submission(conn, 6, trigger='test')
            self.assertEqual(again['sent'], 0)
            self.assertEqual(again['skipped'], sent_first)
            self.assertFalse(SMTP.called)
        conn.close()

    def test_24_notify_submission_skips_when_email_disabled(self):
        os.environ['CSCD_DISABLE_EMAIL'] = 'yes'
        conn = _conn()
        self._prepare_submitted(conn)
        before = conn.execute('SELECT COUNT(*) AS c FROM email_dispatches').fetchone()['c']
        with patch.object(mail.smtplib, 'SMTP') as SMTP:
            result = mail.notify_submission(conn, 6, trigger='test-disabled')
            conn.commit()
            self.assertTrue(result['disabled'])
            self.assertEqual(result['sent'], 0)
            self.assertFalse(SMTP.called)
        after = conn.execute('SELECT COUNT(*) AS c FROM email_dispatches').fetchone()['c']
        self.assertEqual(after, before)
        conn.close()

    def test_25_non_canonical_and_non_submitted_are_skipped(self):
        conn = _conn()
        self._prepare_submitted(conn, approval_type='Legacy Non-Canonical Feasibility')
        self.assertEqual(mail.plan_submission_emails(conn, 6), [])
        self._prepare_submitted(conn, status='Ready for Submission')
        self.assertEqual(mail.plan_submission_emails(conn, 6), [])
        with patch.object(mail.smtplib, 'SMTP') as SMTP:
            os.environ['CSCD_DISABLE_EMAIL'] = 'no'
            result = mail.notify_submission(conn, 6)
            self.assertEqual(result['planned'], 0)
            self.assertEqual(result['sent'], 0)
            self.assertFalse(SMTP.called)
        conn.close()

    def test_26_after_commit_helper_does_not_raise_when_smtp_disabled(self):
        os.environ['CSCD_DISABLE_EMAIL'] = 'yes'
        conn = _conn()
        self._prepare_submitted(conn)
        conn.close()
        with patch.object(mail.smtplib, 'SMTP') as SMTP:
            mail.notify_submission_after_commit(6)
            self.assertFalse(SMTP.called)

    def test_27_deadline_send_unchanged_when_submission_rows_exist(self):
        """Recording a Submitted dispatch does not alter deadline reminder de-dupe keys."""
        os.environ['CSCD_DISABLE_EMAIL'] = 'no'
        conn = _conn()
        self._prepare_submitted(conn)
        with patch.object(mail.smtplib, 'SMTP') as SMTP:
            server = MagicMock()
            SMTP.return_value.__enter__.return_value = server
            mail.notify_submission(conn, 6, trigger='test')
            conn.commit()
        # Restore a validity window so the deadline planner has work (approval 2 fixture).
        conn.execute(
            "UPDATE approvals SET current_status = 'Approved', validity_expiry_date = ?, "
            "renewal_due_date = NULL, official_deadline = NULL, "
            "approval_type = 'NOC for Height Clearance' WHERE id = 2",
            (_iso(TODAY + timedelta(days=10)),))
        conn.commit()
        with patch.object(mail.smtplib, 'SMTP') as SMTP:
            server = MagicMock()
            SMTP.return_value.__enter__.return_value = server
            result = mail.send_deadline_emails(conn, today=TODAY, trigger='test')
            conn.commit()
            self.assertGreater(result['sent'], 0)
            self.assertFalse(any(e['reminder_type'] == mail.SUBMISSION for e in result['emails']))
        conn.close()


if __name__ == '__main__':
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(_TEMP_DIR, ignore_errors=True)
