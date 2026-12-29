"""
Tests for project creation and for the automatic due-date / renewal reminders.

Isolated exactly like verify_system.py and verify_auth.py: importing this module creates a
temporary directory and points CSCD_DATABASE_PATH / CSCD_UPLOAD_FOLDER into it before the
application is imported, every test starts from a freshly seeded temporary database with
throwaway passwords, and the directory is deleted afterwards. The original database and the
development database are never opened. Reminder dates are passed in explicitly, so no test
depends on the real calendar date.

Run:  python verify_projects_notifications.py
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import os
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from datetime import date, timedelta
from unittest import mock

import verify_system as vs
from verify_auth import AuthTestCase

import notifications as nt
from database import ensure_notification_schema, legacy_db_path

app = vs.app
PINNED = date(2026, 11, 18)          # the date CSCD_TODAY pins the running app to in tests
TODAY = date(2027, 3, 10)            # an arbitrary "today" for calling the check directly

EXEC_ID, MANAGER_ID, ADMIN_ID, SANJAY_ID, SNEHA_ID = 3, 2, 1, 5, 4


def iso(d):
    return d.isoformat()


def valid_project(**overrides):
    base = {
        'code': 'PRJ-TEST-001', 'name': 'My Home Test Towers', 'location': 'Kokapet, Hyderabad',
        'project_manager': 'Anand Mahindra', 'start_date': '2026-11-18', 'estimated_completion': '',
        'status': 'Statutory Clearance', 'rera_number': '', 'project_type': 'Residential High-Rise',
        'total_builtup_area': '', 'description': '',
    }
    base.update(overrides)
    return base


# ============================================================================
# PART 1: ADD NEW PROJECT
# ============================================================================
class TestProjectCreation(AuthTestCase):
    def project_count(self):
        return self.one('SELECT COUNT(*) FROM projects')[0]

    def test_01_admin_and_manager_can_create_and_it_appears_everywhere(self):
        for i, user in enumerate(('admin', 'legal_manager')):
            client = self.as_user(user)
            before = self.project_count()
            body = valid_project(code=f'PRJ-NEW-{i}', name=f'New Project {i}', rera_number=f'P0240000{i}')
            res = client.post('/api/projects', json=body)
            self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
            data = res.json
            self.assertTrue(data['success'])
            self.assertEqual(data['project']['code'], f'PRJ-NEW-{i}')
            self.assertEqual(data['project']['total_approvals'], 0)
            self.assertEqual(self.project_count(), before + 1)

            listing = client.get('/api/projects').json
            self.assertIn(f'PRJ-NEW-{i}', [p['code'] for p in listing])
            detail = client.get(f"/api/projects/{data['id']}").json
            self.assertEqual(detail['name'], f'New Project {i}')
            kpis = client.get('/api/stats').json['kpis']
            self.assertEqual(kpis['total_projects'], len(listing))

    def test_02_values_are_trimmed_and_saved_in_the_configured_database(self):
        client = self.as_user('legal_manager')
        res = client.post('/api/projects', json=valid_project(
            code='  PRJ-TRIM-1  ', name='  Trimmed Name ', location=' Gachibowli ', project_manager=' A. Person ',
            estimated_completion='2030-01-31'))
        self.assertEqual(res.status_code, 201)
        row = self.one('SELECT * FROM projects WHERE id = ?', (res.json['id'],))
        self.assertEqual((row['code'], row['name'], row['location'], row['project_manager']),
                         ('PRJ-TRIM-1', 'Trimmed Name', 'Gachibowli', 'A. Person'))
        self.assertEqual(row['estimated_completion'], '2030-01-31')

    def test_03_audit_entry_uses_the_signed_in_user_not_the_request(self):
        client = self.as_user('legal_manager')
        res = client.post('/api/projects', json=dict(valid_project(), created_by_user='Somebody Else', created_by_role='Legal Manager'))
        self.assertEqual(res.status_code, 201)
        log = self.one("SELECT * FROM activity_logs WHERE project_id = ? AND action_type = 'RECORD_CREATED'", (res.json['id'],))
        self.assertEqual(log['user_name'], 'Pooja Nambiar')
        self.assertEqual(log['user_role'], 'Legal Manager')

    def test_04_missing_and_blank_required_fields_are_rejected_per_field(self):
        client = self.as_user('admin')
        before = self.project_count()
        for field in ('code', 'name', 'location', 'project_manager', 'start_date', 'status'):
            for blank in ('', '   ', None):
                body = valid_project()
                body[field] = blank
                res = client.post('/api/projects', json=body)
                self.assertEqual(res.status_code, 400, f'{field}={blank!r}')
                self.assertIn(field, res.json['field_errors'], f'{field}={blank!r}')
                self.assertIn('required', res.json['field_errors'][field])
        body = valid_project()
        del body['name']
        res = client.post('/api/projects', json=body)
        self.assertEqual(res.status_code, 400)
        self.assertIn('name', res.json['field_errors'])
        self.assertEqual(self.project_count(), before, 'a rejected request must not create a project')

    def test_05_all_missing_fields_are_reported_together(self):
        res = self.as_user('admin').post('/api/projects', json={})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.json['field_errors']),
                         {'code', 'name', 'location', 'project_manager', 'start_date', 'status'})

    def test_06_invalid_values_are_rejected(self):
        client = self.as_user('admin')
        before = self.project_count()
        cases = [
            ('status', 'Bogus Stage'), ('start_date', 'garbage'), ('start_date', '2026-02-30'),
            ('start_date', '18/11/2026'), ('estimated_completion', 'soon'), ('estimated_completion', '2026-13-01'),
            ('estimated_completion', '2020-01-01'),               # before the 2026-11-18 start date
            ('code', 'bad;code'), ('code', '-LEADING'), ('code', 'x'), ('code', 'A' * 41),
            ('name', 'N' * 151), ('location', 'L' * 201), ('description', 'D' * 2001),
            ('code', 12345), ('name', ['a']), ('project_manager', {'a': 1}), ('status', 7), ('start_date', 20261118),
        ]
        for field, value in cases:
            res = client.post('/api/projects', json=valid_project(**{field: value}))
            self.assertEqual(res.status_code, 400, f'{field}={value!r} was accepted ({res.status_code})')
            self.assertIn(field, res.json['field_errors'], f'{field}={value!r}')
        self.assertEqual(self.project_count(), before)

    def test_07_a_malformed_body_is_a_clear_400_not_a_server_error(self):
        client = self.as_user('admin')
        for kwargs in ({'data': 'not json', 'content_type': 'application/json'},
                       {'json': ['a', 'list']}, {'json': 'a string'}, {'data': '', 'content_type': 'application/json'}):
            res = client.post('/api/projects', **kwargs)
            self.assertEqual(res.status_code, 400, kwargs)
            self.assertIn('error', res.json)

    def test_08_duplicate_code_is_rejected_ignoring_case_and_spaces(self):
        client = self.as_user('admin')
        self.assertEqual(client.post('/api/projects', json=valid_project()).status_code, 201)
        before = self.project_count()
        for code in ('PRJ-TEST-001', 'prj-test-001', '  PRJ-TEST-001 '):
            res = client.post('/api/projects', json=valid_project(code=code, name='Another Name'))
            self.assertEqual(res.status_code, 409, code)
            self.assertIn('code', res.json['field_errors'])
            self.assertIn('already', res.json['field_errors']['code'])
        # an existing sample project's code is protected too
        res = client.post('/api/projects', json=valid_project(code='prj-hyd-001', name='Yet Another'))
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.project_count(), before)

    def test_09_duplicate_name_in_same_location_and_duplicate_rera_are_rejected(self):
        client = self.as_user('admin')
        self.assertEqual(client.post('/api/projects', json=valid_project(rera_number='P02400001234')).status_code, 201)
        res = client.post('/api/projects', json=valid_project(code='PRJ-OTHER', name='MY HOME TEST TOWERS', location='kokapet, hyderabad'))
        self.assertEqual(res.status_code, 409)
        self.assertIn('name', res.json['field_errors'])
        res = client.post('/api/projects', json=valid_project(code='PRJ-OTHER', name='Different', rera_number='p02400001234'))
        self.assertEqual(res.status_code, 409)
        self.assertIn('rera_number', res.json['field_errors'])
        # same name in a different location is a different project
        res = client.post('/api/projects', json=valid_project(code='PRJ-OTHER', location='Warangal'))
        self.assertEqual(res.status_code, 201)

    def test_10_rejected_requests_leave_existing_projects_untouched(self):
        client = self.as_user('admin')
        original = [dict(r) for r in self._rows()]
        client.post('/api/projects', json=valid_project(code='PRJ-HYD-001', name='Overwrite attempt'))
        client.post('/api/projects', json=valid_project(status='Nope'))
        self.assertEqual([dict(r) for r in self._rows()], original)

    def _rows(self):
        conn = sqlite3.connect(vs._TEMP_DB)
        conn.row_factory = sqlite3.Row
        try:
            return conn.execute('SELECT * FROM projects ORDER BY id').fetchall()
        finally:
            conn.close()

    def test_11_executive_cannot_create_projects(self):
        before = self.project_count()
        res = self.as_user('legal_exec').post('/api/projects', json=valid_project())
        self.assertEqual(res.status_code, 403)
        self.assertIn('not permitted', res.json['error'])
        self.assertEqual(self.anonymous().post('/api/projects', json=valid_project()).status_code, 401)
        self.assertEqual(self.project_count(), before)

    def test_12_executive_stays_read_only_for_project_mutations(self):
        client = self.as_user('legal_exec')
        self.assertEqual(client.get('/api/projects').status_code, 200)
        pid = self.one('SELECT id FROM projects ORDER BY id LIMIT 1')[0]
        self.assertEqual(client.put(f'/api/projects/{pid}', json={'name': 'Renamed'}).status_code, 403)
        self.assertEqual(client.delete(f'/api/projects/{pid}').status_code, 403)

    def test_13_a_database_error_rolls_back_and_is_reported(self):
        client = self.as_user('admin')
        before = self.project_count()

        class Failing:
            """Wraps the real connection; the audit-log insert fails after the project insert succeeded."""
            def __init__(self, conn): self._c = conn
            def cursor(self):
                inner = self._c.cursor()
                class Cur:
                    def execute(_, sql, params=()):
                        if 'INTO activity_logs' in sql:
                            raise sqlite3.OperationalError('simulated failure')
                        return inner.execute(sql, params)
                    def __getattr__(_, name): return getattr(inner, name)
                return Cur()
            def __getattr__(self, name): return getattr(self._c, name)

        import app as app_module
        original = app_module.get_db_connection

        def failing_connection(*a, **k):
            conn = original(*a, **k)
            return Failing(conn)

        with mock.patch.object(app_module, 'get_db_connection', failing_connection):
            res = client.post('/api/projects', json=valid_project(code='PRJ-ROLLBACK', name='Rollback Project'))
        self.assertEqual(res.status_code, 500)
        self.assertIn('Nothing was created', res.json['error'])
        self.assertEqual(self.project_count(), before, 'the project insert must be rolled back with the failed audit entry')


# ============================================================================
# PART 2: REMINDER GENERATION
# ============================================================================
class ReminderTestCase(AuthTestCase):
    def fresh(self, approval_id=1, **cols):
        """Blank every approval's reminder dates and all notifications, then configure one approval."""
        self.execute("UPDATE approvals SET official_deadline = NULL, validity_expiry_date = NULL, "
                     "renewal_due_date = NULL, renewal_required = 0")
        self.execute('DELETE FROM notifications')
        defaults = {'current_status': 'Documents Pending', 'assigned_to_id': EXEC_ID, 'assigned_by_name': 'Pooja Nambiar',
                    'internal_reviewer_id': MANAGER_ID}
        defaults.update(cols)
        self.configure(approval_id, **defaults)

    def configure(self, approval_id, **cols):
        sets = ', '.join(f'{k} = ?' for k in cols)
        self.execute(f'UPDATE approvals SET {sets} WHERE id = ?', (*cols.values(), approval_id))

    def check(self, today, **kw):
        conn = sqlite3.connect(vs._TEMP_DB)
        conn.row_factory = sqlite3.Row
        try:
            return nt.run_notification_check(conn, today=today, trigger='test', **kw)
        finally:
            conn.close()

    def reminders(self, approval_id=None, reminder_type=None):
        sql = "SELECT * FROM notifications WHERE reminder_type IS NOT NULL AND reminder_type != 'SUMMARY'"
        params = []
        if approval_id is not None:
            sql += ' AND approval_id = ?'
            params.append(approval_id)
        if reminder_type:
            sql += ' AND reminder_type = ?'
            params.append(reminder_type)
        conn = sqlite3.connect(vs._TEMP_DB)
        conn.row_factory = sqlite3.Row
        try:
            return conn.execute(sql + ' ORDER BY id', params).fetchall()
        finally:
            conn.close()

    def recipients(self, **kw):
        return sorted({r['recipient_user_id'] for r in self.reminders(**kw)})


class TestDueDateReminders(ReminderTestCase):
    def test_01_reminders_are_created_exactly_30_7_and_1_day_before(self):
        for days, milestone in ((30, '30_DAYS'), (7, '7_DAYS'), (1, '1_DAY')):
            with self.subTest(days=days):
                self.fresh(official_deadline=iso(TODAY + timedelta(days=days)))
                self.check(TODAY)
                rows = self.reminders(1)
                self.assertEqual({r['reminder_type'] for r in rows}, {'DUE_DATE'})
                self.assertEqual({r['milestone'] for r in rows}, {milestone})
                self.assertEqual({r['target_date'] for r in rows}, {iso(TODAY + timedelta(days=days))})
                self.assertEqual(sorted(r['recipient_user_id'] for r in rows), [MANAGER_ID, EXEC_ID])
                self.assertIn('My Home Avatar', rows[0]['title'])
                self.assertIn('My Home Avatar', rows[0]['message'])
                self.assertNotIn('LGL-2026-001', rows[0]['title'])
                self.assertRegex(rows[0]['title'], r'(Due|Overdue)')

    def test_02_no_reminder_on_other_days(self):
        for days in (60, 31, 29, 15, 8, 6, 5, 3, 2, 0):
            with self.subTest(days=days):
                self.fresh(official_deadline=iso(TODAY + timedelta(days=days)))
                result = self.check(TODAY)
                self.assertEqual(self.reminders(1), [], f'unexpected reminder {days} days ahead')
                if days > 7:    # within 7 days only the Legal Manager summary may be created
                    self.assertEqual(result['created'], 0)

    def test_03_overdue_notice_is_created_once(self):
        self.fresh(official_deadline=iso(TODAY - timedelta(days=3)))
        self.check(TODAY)
        rows = self.reminders(1)
        self.assertEqual({r['milestone'] for r in rows}, {'PASSED'})
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r['title'].startswith('Overdue:') and r['type'] == 'URGENT' for r in rows))
        self.assertIn('3 days ago', rows[0]['message'])
        for later in range(1, 6):             # days go by: still just the one notice
            self.check(TODAY + timedelta(days=later))
        self.assertEqual(len(self.reminders(1)), 2)

    def test_04_dates_that_have_already_passed_only_produce_the_overdue_notice(self):
        self.fresh(official_deadline=iso(TODAY - timedelta(days=10)))
        self.check(TODAY)
        self.assertEqual({r['milestone'] for r in self.reminders(1)}, {'PASSED'})

    def test_05_the_full_lifecycle_of_one_deadline(self):
        deadline = TODAY + timedelta(days=40)
        self.fresh(official_deadline=iso(deadline))
        for offset in range(0, 46):
            self.check(TODAY + timedelta(days=offset))
        milestones = [r['milestone'] for r in self.reminders(1) if r['recipient_user_id'] == EXEC_ID]
        self.assertEqual(milestones, ['30_DAYS', '7_DAYS', '1_DAY', 'PASSED'])

    def test_06_changing_the_date_allows_new_reminders_for_the_new_date(self):
        self.fresh(official_deadline=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        self.assertEqual(len(self.reminders(1)), 2)
        self.configure(1, official_deadline=iso(TODAY + timedelta(days=30)))
        self.check(TODAY)
        self.assertEqual(sorted({r['milestone'] for r in self.reminders(1)}), ['30_DAYS', '7_DAYS'])


class TestRenewalReminders(ReminderTestCase):
    def test_01_renewal_and_expiry_reminders_are_separate_from_due_date_reminders(self):
        self.fresh(official_deadline=iso(TODAY + timedelta(days=1)), renewal_required=1,
                   renewal_due_date=iso(TODAY + timedelta(days=30)), validity_expiry_date=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        by_type = {}
        for r in self.reminders(1):
            by_type.setdefault(r['reminder_type'], set()).add((r['milestone'], r['target_date']))
        self.assertEqual(by_type, {
            'DUE_DATE': {('1_DAY', iso(TODAY + timedelta(days=1)))},
            'RENEWAL_DUE': {('30_DAYS', iso(TODAY + timedelta(days=30)))},
            'VALIDITY_EXPIRY': {('7_DAYS', iso(TODAY + timedelta(days=7)))},
        })
        titles = {r['reminder_type']: r['title'] for r in self.reminders(1)}
        self.assertTrue(titles['RENEWAL_DUE'].startswith('Renewal due'))
        self.assertTrue(titles['VALIDITY_EXPIRY'].startswith('Validity expires'))
        self.assertTrue(titles['DUE_DATE'].startswith('Due '))

    def test_02_the_due_date_is_never_used_as_a_renewal_date_and_vice_versa(self):
        # Only a due date: no renewal reminders. Only renewal dates: no due-date reminder.
        self.fresh(official_deadline=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        self.assertEqual({r['reminder_type'] for r in self.reminders(1)}, {'DUE_DATE'})
        self.fresh(renewal_required=1, renewal_due_date=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        self.assertEqual({r['reminder_type'] for r in self.reminders(1)}, {'RENEWAL_DUE'})

    def test_03_each_renewal_milestone(self):
        for days, milestone in ((30, '30_DAYS'), (7, '7_DAYS'), (1, '1_DAY')):
            for field, rtype in (('renewal_due_date', 'RENEWAL_DUE'), ('validity_expiry_date', 'VALIDITY_EXPIRY')):
                with self.subTest(days=days, field=field):
                    self.fresh(current_status='Approved', renewal_required=1, **{field: iso(TODAY + timedelta(days=days))})
                    self.check(TODAY)
                    rows = self.reminders(1)
                    self.assertEqual({(r['reminder_type'], r['milestone']) for r in rows}, {(rtype, milestone)})

    def test_04_renewal_date_passed_and_expiry_passed(self):
        self.fresh(current_status='Approved', renewal_required=1,
                   renewal_due_date=iso(TODAY - timedelta(days=2)), validity_expiry_date=iso(TODAY - timedelta(days=5)))
        self.check(TODAY)
        rows = {r['reminder_type']: r for r in self.reminders(1) if r['recipient_user_id'] == EXEC_ID}
        self.assertEqual(rows['RENEWAL_DUE']['milestone'], 'PASSED')
        self.assertTrue(rows['RENEWAL_DUE']['title'].startswith('Renewal overdue:'))
        self.assertEqual(rows['VALIDITY_EXPIRY']['milestone'], 'PASSED')
        self.assertTrue(rows['VALIDITY_EXPIRY']['title'].startswith('Expired:'))
        self.assertTrue(all(r['type'] == 'URGENT' for r in rows.values()))
        self.check(TODAY + timedelta(days=1))
        self.assertEqual(len(self.reminders(1)), 4, 'the expired / overdue notices are sent once')

    def test_05_approved_certificates_still_get_renewal_but_not_due_date_reminders(self):
        self.fresh(current_status='Approved', official_deadline=iso(TODAY + timedelta(days=7)), renewal_required=1,
                   renewal_due_date=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        self.assertEqual({r['reminder_type'] for r in self.reminders(1)}, {'RENEWAL_DUE'})

    def test_06_renewal_reminders_are_not_duplicated(self):
        self.fresh(current_status='Approved', renewal_required=1, renewal_due_date=iso(TODAY + timedelta(days=30)))
        self.check(TODAY)
        n = len(self.reminders(1))
        self.assertGreater(n, 0)
        again = self.check(TODAY)
        self.assertEqual(again['created'], 0)
        self.assertEqual(len(self.reminders(1)), n)


class TestEligibilityAndSafety(ReminderTestCase):
    def test_01_completed_and_closed_approvals_do_not_generate_due_date_reminders(self):
        for status in ('Approved', 'Rejected', 'Expired'):
            for days in (30, 7, 1, -4):
                with self.subTest(status=status, days=days):
                    self.fresh(current_status=status, official_deadline=iso(TODAY + timedelta(days=days)))
                    self.check(TODAY)
                    self.assertEqual(self.reminders(1, 'DUE_DATE'), [])

    def test_01b_filed_applications_do_not_generate_due_date_reminders(self):
        """The official deadline is a filing deadline: once filed it has been met, whatever the
        submission date typed on an unfiled approval says."""
        for status in ('Submitted', 'Under Review', 'Clarification Required'):
            for days in (30, 7, 1, -4):
                with self.subTest(status=status, days=days):
                    self.fresh(current_status=status, official_deadline=iso(TODAY + timedelta(days=days)))
                    self.check(TODAY)
                    self.assertEqual(self.reminders(1, 'DUE_DATE'), [])
        self.fresh(current_status='Ready for Submission', official_deadline=iso(TODAY - timedelta(days=4)),
                   submission_date=iso(TODAY - timedelta(days=6)))
        self.check(TODAY)
        self.assertEqual({r['milestone'] for r in self.reminders(1, 'DUE_DATE')}, {'PASSED'})

    def test_01c_an_expired_certificate_gets_the_expiry_notice_not_a_renewal_overdue_notice(self):
        self.fresh(current_status='Expired', renewal_required=1,
                   renewal_due_date=iso(TODAY - timedelta(days=6)), validity_expiry_date=iso(TODAY - timedelta(days=4)))
        self.check(TODAY)
        self.assertEqual(self.reminders(1, 'RENEWAL_DUE'), [])
        self.assertEqual({r['milestone'] for r in self.reminders(1, 'VALIDITY_EXPIRY')}, {'PASSED'})

    def test_02_rejected_approvals_never_generate_renewal_reminders(self):
        for days in (30, 7, 1, -4):
            with self.subTest(days=days):
                self.fresh(current_status='Rejected', renewal_required=1,
                           renewal_due_date=iso(TODAY + timedelta(days=days)),
                           validity_expiry_date=iso(TODAY + timedelta(days=days)))
                self.check(TODAY)
                self.assertEqual(self.reminders(1), [])

    def test_03_approvals_that_do_not_track_renewal_get_no_renewal_reminders(self):
        self.fresh(current_status='Approved', renewal_required=0,
                   renewal_due_date=iso(TODAY + timedelta(days=7)), validity_expiry_date=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        self.assertEqual(self.reminders(1), [])

    def test_04_missing_and_invalid_dates_are_handled_safely(self):
        bad = [None, '', '   ', 'garbage', '2026-02-30', '31/12/2026', '2026-13-01', '0000-00-00', '2026-1-5', 20261118]
        for value in bad:
            with self.subTest(value=value):
                self.fresh(official_deadline=value, renewal_required=1, renewal_due_date=value, validity_expiry_date=value)
                result = self.check(TODAY)
                self.assertEqual(result['created'], 0)
                self.assertEqual(self.reminders(), [])

    def test_05_one_bad_record_does_not_stop_the_others(self):
        self.fresh(official_deadline='garbage')
        self.configure(4, official_deadline=iso(TODAY + timedelta(days=7)), current_status='Ready for Submission',
                       assigned_to_id=EXEC_ID, assigned_by_name='Pooja Nambiar', internal_reviewer_id=None)
        self.check(TODAY)
        self.assertEqual(self.reminders(1), [])
        self.assertGreater(len(self.reminders(4)), 0)

    def test_06_running_twice_creates_no_duplicates(self):
        self.fresh(official_deadline=iso(TODAY + timedelta(days=7)), renewal_required=1,
                   renewal_due_date=iso(TODAY + timedelta(days=1)))
        first = self.check(TODAY)
        self.assertGreater(first['created'], 0)
        total = self.one('SELECT COUNT(*) FROM notifications')[0]
        second = self.check(TODAY)
        third = self.check(TODAY)
        self.assertEqual((second['created'], third['created']), (0, 0))
        self.assertEqual(second['duplicates'], first['created'])
        self.assertEqual(self.one('SELECT COUNT(*) FROM notifications')[0], total)

    def test_07_the_database_itself_refuses_a_duplicate(self):
        self.fresh(official_deadline=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        row = self.reminders(1)[0]
        conn = sqlite3.connect(vs._TEMP_DB)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""INSERT INTO notifications (title, message, type, approval_id, project_id,
                                  recipient_user_id, reminder_type, milestone, target_date, dedupe_key)
                                VALUES ('dup', 'dup', 'INFO', ?, ?, ?, ?, ?, ?, ?)""",
                             (row['approval_id'], row['project_id'], row['recipient_user_id'], row['reminder_type'],
                              row['milestone'], row['target_date'], row['dedupe_key']))
        finally:
            conn.close()

    def test_08_dry_run_writes_nothing(self):
        self.fresh(official_deadline=iso(TODAY + timedelta(days=7)))
        before = self.one('SELECT COUNT(*) FROM notifications')[0]
        runs_before = self.one('SELECT COUNT(*) FROM notification_runs')[0]
        result = self.check(TODAY, dry_run=True)
        self.assertGreater(result['created'], 0)
        self.assertEqual(self.one('SELECT COUNT(*) FROM notifications')[0], before)
        self.assertEqual(self.one('SELECT COUNT(*) FROM notification_runs')[0], runs_before)

    def test_09_every_run_is_recorded(self):
        self.fresh(official_deadline=iso(TODAY + timedelta(days=7)))
        result = self.check(TODAY)
        run = self.one('SELECT * FROM notification_runs ORDER BY id DESC LIMIT 1')
        self.assertEqual((run['run_date'], run['trigger_source'], run['created_count']),
                         (iso(TODAY), 'test', result['created']))


class TestRecipients(ReminderTestCase):
    def test_01_executive_and_linked_manager_only(self):
        self.fresh(official_deadline=iso(TODAY + timedelta(days=7)))          # Kiran, assigned by / reviewed by Pooja
        self.check(TODAY)
        self.assertEqual(self.recipients(approval_id=1), [MANAGER_ID, EXEC_ID])   # not Sneha, Vikram or Sanjay

    def test_02_an_approval_run_by_the_admin_does_not_go_to_the_manager(self):
        self.fresh(assigned_to_id=SNEHA_ID, assigned_by_name='Vikramaditya Sharma', internal_reviewer_id=ADMIN_ID,
                   official_deadline=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        self.assertEqual(self.recipients(approval_id=1), sorted([SNEHA_ID, ADMIN_ID]))

    def test_03_a_manager_who_owns_the_approval_is_the_recipient(self):
        self.fresh(assigned_to_id=MANAGER_ID, assigned_by_name='Vikramaditya Sharma', internal_reviewer_id=None,
                   official_deadline=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        self.assertEqual(self.recipients(approval_id=1), sorted([MANAGER_ID, ADMIN_ID]))

    def test_04_an_approval_nobody_supervises_goes_to_the_legal_managers(self):
        self.fresh(assigned_to_id=None, assigned_by_name='Legal Manager', internal_reviewer_id=None,
                   official_deadline=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        self.assertEqual(self.recipients(approval_id=1), sorted([ADMIN_ID, MANAGER_ID]))

    def test_05_unassigned_but_supervised_does_not_fall_back_to_all_managers(self):
        self.fresh(assigned_to_id=None, assigned_by_name='Vikramaditya Sharma', internal_reviewer_id=ADMIN_ID,
                   official_deadline=iso(TODAY + timedelta(days=7)))
        self.check(TODAY)
        self.assertEqual(self.recipients(approval_id=1), [ADMIN_ID])

    def test_06_inactive_users_receive_nothing(self):
        self.fresh(official_deadline=iso(TODAY + timedelta(days=7)))
        self.execute('UPDATE users SET active = 0 WHERE id = ?', (EXEC_ID,))
        self.check(TODAY)
        # Inactive assignee drops out; the linked Legal Manager (Pooja) remains.
        self.assertEqual(self.recipients(approval_id=1), [MANAGER_ID])

    def test_07_unrelated_executive_never_receives_individual_reminders(self):
        self.fresh(official_deadline=iso(TODAY + timedelta(days=1)), renewal_required=1,
                   renewal_due_date=iso(TODAY - timedelta(days=1)))
        self.check(TODAY)
        self.assertNotIn(SANJAY_ID, self.recipients())

    def test_08_legal_managers_get_one_daily_summary_others_get_none(self):
        self.fresh(official_deadline=iso(TODAY - timedelta(days=2)))
        self.check(TODAY)
        self.check(TODAY)
        conn = sqlite3.connect(vs._TEMP_DB)
        rows = conn.execute("SELECT recipient_user_id, approval_id, message FROM notifications "
                            "WHERE reminder_type = 'SUMMARY'").fetchall()
        conn.close()
        self.assertEqual(sorted(r[0] for r in rows), sorted([ADMIN_ID, MANAGER_ID]))
        self.assertTrue(all(r[1] is None for r in rows))
        by_user = {r[0]: r[2] for r in rows}
        self.assertIn('1 approval overdue', by_user[ADMIN_ID])
        self.assertIn('without an assignee', by_user[ADMIN_ID])
        self.assertIn('1 approval overdue', by_user[MANAGER_ID])
        self.assertIn('without an assignee', by_user[MANAGER_ID])

    def test_09_no_summary_when_there_is_nothing_to_report(self):
        self.fresh()                                   # no dates at all
        self.check(TODAY)
        self.assertEqual(self.one('SELECT COUNT(*) FROM notifications')[0], 0)


# ============================================================================
# PART 3: ROLE-BASED ACCESS TO NOTIFICATIONS
# ============================================================================
class TestNotificationAccess(ReminderTestCase):
    def ids(self, user):
        return {n['id']: n for n in self.as_user(user).get('/api/notifications').json['notifications']}

    def scenario(self):
        """Approval 1: Kiran + Pooja. Approval 5: Pooja only. One overdue approval -> summaries."""
        self.fresh(official_deadline=iso(PINNED + timedelta(days=7)))
        self.configure(5, current_status='Ready for Submission', assigned_to_id=MANAGER_ID, assigned_by_name='Pooja Nambiar',
                       internal_reviewer_id=None, official_deadline=iso(PINNED + timedelta(days=1)))
        self.configure(9, current_status='Ready for Submission', assigned_to_id=SNEHA_ID, assigned_by_name='Vikramaditya Sharma',
                       internal_reviewer_id=ADMIN_ID, official_deadline=iso(PINNED - timedelta(days=2)))
        self.check(PINNED)

    def test_01_unauthenticated_users_cannot_use_notification_apis(self):
        client = self.anonymous()
        self.assertEqual(client.get('/api/notifications').status_code, 401)
        self.assertEqual(client.patch('/api/notifications/1/read').status_code, 401)
        self.assertEqual(client.post('/api/notifications/mark-all-read').status_code, 401)
        self.assertEqual(client.post('/api/notifications/run-check').status_code, 401)

    def test_02_each_role_sees_only_its_own_notifications(self):
        self.scenario()
        exec_view = self.ids('legal_exec')
        self.assertEqual({n['approval_id'] for n in exec_view.values()}, {1})
        manager_view = self.ids('legal_manager')
        self.assertEqual({n['approval_id'] for n in manager_view.values()} | {None}, {1, 5, None})
        self.assertIn('SUMMARY', {n['reminder_type'] for n in manager_view.values()})
        admin_view = self.ids('admin')
        self.assertEqual({(n['reminder_type'], n['approval_id']) for n in admin_view.values()},
                         {('SUMMARY', None), ('DUE_DATE', 9)})
        self.assertFalse(set(exec_view) & set(manager_view))

    def test_03_notifications_carry_what_the_bell_needs(self):
        self.scenario()
        item = next(iter(self.ids('legal_exec').values()))
        for key in ('id', 'title', 'message', 'type', 'created_at', 'is_read', 'approval_id', 'approval_code',
                    'project_id', 'project_name', 'reminder_type', 'milestone', 'target_date'):
            self.assertIn(key, item)
        self.assertEqual((item['approval_code'], item['project_name'], item['is_read']),
                         ('LGL-2026-001', 'My Home Avatar', 0))
        self.assertNotIn('recipient_user_id', item)

    def test_04_seeded_general_notifications_reach_legal_managers(self):
        manager = self.ids('legal_manager')
        self.assertGreater(len(manager), 0)
        for n in manager.values():
            self.assertIsNone(n['reminder_type'])

    def test_05_executive_sees_general_notifications_only_for_own_approvals(self):
        view = self.ids('legal_exec')
        own = {r[0] for r in self.rows('SELECT id FROM approvals WHERE assigned_to_id = ?', (EXEC_ID,))}
        for n in view.values():
            self.assertTrue(n['approval_id'] is None or n['approval_id'] in own)

    def rows(self, sql, params=()):
        conn = sqlite3.connect(vs._TEMP_DB)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def test_06_mark_one_read_only_affects_that_user(self):
        self.scenario()
        exec_client = self.as_user('legal_exec')
        manager_client = self.as_user('legal_manager')
        e = exec_client.get('/api/notifications').json
        m = manager_client.get('/api/notifications').json
        target = next(n for n in e['notifications'] if n['approval_id'] == 1)
        self.assertEqual(exec_client.patch(f"/api/notifications/{target['id']}/read").status_code, 200)
        e2 = exec_client.get('/api/notifications').json
        self.assertEqual(e2['unread_count'], e['unread_count'] - 1)
        self.assertEqual(next(n for n in e2['notifications'] if n['id'] == target['id'])['is_read'], 1)
        self.assertEqual(manager_client.get('/api/notifications').json['unread_count'], m['unread_count'])

    def test_07_a_shared_general_notification_is_read_per_user(self):
        manager_client, admin_client = self.as_user('legal_manager'), self.as_user('admin')
        shared = next(n for n in manager_client.get('/api/notifications').json['notifications'] if not n['is_read'])
        admin_before = admin_client.get('/api/notifications').json['unread_count']
        self.assertEqual(manager_client.patch(f"/api/notifications/{shared['id']}/read").status_code, 200)
        self.assertEqual(admin_client.get('/api/notifications').json['unread_count'], admin_before)

    def test_08_cannot_read_or_mark_someone_elses_notification(self):
        self.scenario()
        manager_only = next(n for n in self.ids('legal_manager').values() if n['approval_id'] == 5)
        summary = next(n for n in self.ids('admin').values() if n['reminder_type'] == 'SUMMARY')
        exec_client = self.as_user('legal_exec')
        self.assertEqual(exec_client.patch(f"/api/notifications/{manager_only['id']}/read").status_code, 404)
        self.assertEqual(exec_client.patch(f"/api/notifications/{summary['id']}/read").status_code, 404)
        self.assertEqual(exec_client.patch('/api/notifications/999999/read').status_code, 404)

    def test_09_mark_all_read_only_affects_the_caller_and_what_they_can_see(self):
        self.scenario()
        exec_client, manager_client, admin_client = (self.as_user(u) for u in ('legal_exec', 'legal_manager', 'admin'))
        manager_unread = manager_client.get('/api/notifications').json['unread_count']
        admin_unread = admin_client.get('/api/notifications').json['unread_count']
        self.assertGreater(exec_client.get('/api/notifications').json['unread_count'], 0)
        self.assertEqual(exec_client.post('/api/notifications/mark-all-read').status_code, 200)
        self.assertEqual(exec_client.get('/api/notifications').json['unread_count'], 0)
        self.assertEqual(manager_client.get('/api/notifications').json['unread_count'], manager_unread)
        self.assertEqual(admin_client.get('/api/notifications').json['unread_count'], admin_unread)
        hidden = self.rows("SELECT COUNT(*) FROM notification_reads WHERE user_id = ? AND notification_id IN "
                           "(SELECT id FROM notifications WHERE recipient_user_id IS NOT NULL AND recipient_user_id != ?)",
                           (EXEC_ID, EXEC_ID))[0][0]
        self.assertEqual(hidden, 0)

    def test_10_manual_trigger_is_limited_to_admin_and_legal_manager(self):
        self.fresh(official_deadline=iso(PINNED + timedelta(days=7)))
        for user, status in (('legal_exec', 403),):
            self.assertEqual(self.as_user(user).post('/api/notifications/run-check').status_code, status, user)
        self.assertEqual(self.one('SELECT COUNT(*) FROM notifications')[0], 0)
        res = self.as_user('legal_manager').post('/api/notifications/run-check')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json['success'])
        self.assertEqual(res.json['run_date'], iso(PINNED))
        self.assertGreater(res.json['created'], 0)
        self.assertNotIn('notifications', res.json, 'the trigger must not reveal other people\'s notifications')
        again = self.as_user('admin').post('/api/notifications/run-check')
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json['created'], 0)
        self.assertEqual(again.json['duplicates'], res.json['created'])

    def test_11_last_check_is_shown_to_admin_and_manager_only(self):
        self.as_user('admin').post('/api/notifications/run-check')
        self.assertIsNotNone(self.as_user('admin').get('/api/notifications').json['last_check'])
        self.assertIsNotNone(self.as_user('legal_manager').get('/api/notifications').json['last_check'])
        self.assertIsNone(self.as_user('legal_exec').get('/api/notifications').json['last_check'])

    def test_12_the_application_date_comes_from_the_server(self):
        client = self.as_user('legal_exec')
        self.assertEqual(client.get('/api/auth/me').json['today'], iso(PINNED))
        self.assertEqual(client.get('/api/stats').json['as_of_date'], iso(PINNED))


# ============================================================================
# PART 4: SCHEDULING, COMMAND LINE, MIGRATION AND DATE CONFIGURATION
# ============================================================================
class TestSchedulingAndTools(ReminderTestCase):
    def test_01_scheduler_checks_at_startup_and_then_only_once_per_day(self):
        self.fresh(official_deadline=iso(PINNED + timedelta(days=7)))
        scheduler = nt.DailyScheduler(hour=0, minute=0, poll_seconds=0.05)
        scheduler.start()
        try:
            deadline = time.time() + 10
            while time.time() < deadline and self.one("SELECT COUNT(*) FROM notification_runs WHERE trigger_source = 'startup'")[0] == 0:
                time.sleep(0.05)
            time.sleep(0.5)                              # many polls pass; the time is always "due"
        finally:
            scheduler.stop()
            scheduler.join(timeout=5)
        self.assertFalse(scheduler.is_alive())
        triggers = [r[0] for r in self.rows_of('SELECT trigger_source FROM notification_runs')]
        self.assertEqual(triggers, ['startup'], 'after the startup run the same day must not be checked again')
        self.assertGreater(len(self.reminders(1)), 0, 'the scheduled check created reminders without anyone opening the app')

    def rows_of(self, sql):
        conn = sqlite3.connect(vs._TEMP_DB)
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    def test_02_scheduler_runs_the_daily_check_once_per_day_at_the_set_time(self):
        from datetime import datetime as dt
        scheduler = nt.DailyScheduler(hour=7, minute=0)
        scheduler.last_run_day = date(2027, 1, 1)         # last checked the day before
        calls = []
        with mock.patch.object(nt, 'run_check_on_database', lambda trigger, **k: calls.append(trigger) or
                               {'run_date': 'x', 'created': 0, 'duplicates': 0}):
            scheduler.tick(dt(2027, 1, 2, 6, 59))          # before the run time: nothing
            self.assertEqual(calls, [])
            scheduler.tick(dt(2027, 1, 2, 7, 0))           # run time reached: the daily check runs
            self.assertEqual(calls, ['daily'])
            scheduler.tick(dt(2027, 1, 2, 7, 30))          # same day again: nothing
            scheduler.tick(dt(2027, 1, 2, 23, 59))
            self.assertEqual(calls, ['daily'])
            scheduler.tick(dt(2027, 1, 3, 6, 0))           # next morning, before the time
            self.assertEqual(calls, ['daily'])
            scheduler.tick(dt(2027, 1, 3, 9, 15))          # next day's run (server was busy at 07:00)
            self.assertEqual(calls, ['daily', 'daily'])

    def test_03_a_failed_check_does_not_stop_the_scheduler(self):
        calls = []

        def flaky(trigger, **k):
            calls.append(trigger)
            if len(calls) == 1:
                raise RuntimeError('database temporarily unavailable')
            return {'run_date': 'x', 'created': 0, 'duplicates': 0}

        scheduler = nt.DailyScheduler(hour=0, minute=0, poll_seconds=0.05)
        with mock.patch.object(nt, 'run_check_on_database', flaky):
            scheduler.start()
            deadline = time.time() + 5
            while time.time() < deadline and len(calls) < 2:
                time.sleep(0.05)
            alive = scheduler.is_alive()
            scheduler.stop()
            scheduler.join(timeout=5)
        self.assertTrue(alive, 'the scheduler thread must survive a failed check')
        self.assertEqual(calls[:2], ['startup', 'daily'], 'a failed check is retried instead of being counted as done')

    def test_04_scheduler_settings_are_validated_and_can_be_disabled(self):
        self.assertEqual(nt.parse_run_time('07:00'), (7, 0))
        self.assertEqual(nt.parse_run_time('7:05'), (7, 5))
        self.assertEqual(nt.parse_run_time('23:59'), (23, 59))
        for bad in ('', '24:00', '7', '07:60', 'noon', '07:00pm'):
            with self.assertRaises(ValueError, msg=bad):
                nt.parse_run_time(bad)
        with mock.patch.dict(os.environ, {'CSCD_DISABLE_SCHEDULER': 'yes'}):
            self.assertIsNone(nt.start_scheduler())

    def test_05_importing_the_app_does_not_start_a_scheduler(self):
        names = [t.name for t in threading.enumerate()]
        self.assertNotIn('cscd-daily-notifications', names)

    def test_06_application_date_override(self):
        with mock.patch.dict(os.environ, {'CSCD_TODAY': '2027-01-05'}):
            self.assertEqual(nt.app_today(), date(2027, 1, 5))
        for bad in ('2027-02-30', 'tomorrow', '05/01/2027'):
            with mock.patch.dict(os.environ, {'CSCD_TODAY': bad}):
                with self.assertRaises(ValueError):
                    nt.app_today()
        with mock.patch.dict(os.environ, {'CSCD_TODAY': ''}):
            self.assertEqual(nt.app_today(), date.today())

    def test_07_migration_is_additive_and_idempotent(self):
        before = self.rows_of('SELECT id, title, message, type, approval_id, project_id, is_read, created_at FROM notifications ORDER BY id')
        self.assertGreater(len(before), 0)
        conn = sqlite3.connect(vs._TEMP_DB)
        ensure_notification_schema(conn)
        ensure_notification_schema(conn)
        conn.commit()
        conn.close()
        after = self.rows_of('SELECT id, title, message, type, approval_id, project_id, is_read, created_at FROM notifications ORDER BY id')
        self.assertEqual(before, after)
        cols = {r[1] for r in self.rows_of('PRAGMA table_info(notifications)')}
        self.assertTrue({'recipient_user_id', 'reminder_type', 'milestone', 'target_date', 'dedupe_key'} <= cols)

    def test_08_an_old_notifications_table_is_upgraded_in_place(self):
        path = os.path.join(vs._TEMP_DIR, 'old_schema.db')
        conn = sqlite3.connect(path)
        conn.execute("""CREATE TABLE notifications (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                        message TEXT NOT NULL, type TEXT NOT NULL, approval_id INTEGER, project_id INTEGER,
                        is_read INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        conn.execute("INSERT INTO notifications (title, message, type) VALUES ('old', 'old message', 'INFO')")
        conn.commit()
        ensure_notification_schema(conn)
        row = conn.execute('SELECT title, recipient_user_id, dedupe_key FROM notifications').fetchone()
        conn.close()
        os.remove(path)
        self.assertEqual(row, ('old', None, None))

    def _cli(self, *args, db=None):
        root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
        server = os.path.join(root, 'server')
        env = dict(os.environ, CSCD_DATABASE_PATH=db or vs._TEMP_DB, CSCD_UPLOAD_FOLDER=vs._TEMP_UPLOADS)
        env['PYTHONPATH'] = server + os.pathsep + env.get('PYTHONPATH', '')
        script = os.path.join(server, 'run_notifications.py')
        return subprocess.run([sys.executable, script, *args], capture_output=True, text=True,
                              env=env, cwd=root, timeout=120)

    def test_09_command_line_trigger_with_a_chosen_date(self):
        self.fresh(official_deadline='2027-06-08')
        dry = self._cli('--date', '2027-06-01', '--dry-run')
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn('DRY RUN', dry.stdout)
        self.assertIn('Would create', dry.stdout)
        self.assertEqual(self.one('SELECT COUNT(*) FROM notifications')[0], 0)
        real = self._cli('--date', '2027-06-01')
        self.assertEqual(real.returncode, 0, real.stderr)
        self.assertIn('Created', real.stdout)
        self.assertIn('Due in 7 days:', real.stdout)
        self.assertIn('My Home Avatar', real.stdout)
        self.assertGreater(len(self.reminders(1)), 0)
        again = self._cli('--date', '2027-06-01')
        self.assertIn('Created 0 notification(s)', again.stdout)
        # next day of the (simulated) calendar: no reminder for this approval until the 1-day mark
        day2 = self._cli('--date', '2027-06-02').stdout
        self.assertNotIn('Due in 7 days:', day2)
        tomorrow = self._cli('--date', '2027-06-07').stdout
        self.assertIn('Due tomorrow:', tomorrow)
        self.assertIn('My Home Avatar', tomorrow)

    def test_10_command_line_rejects_bad_dates_and_protected_databases(self):
        self.assertEqual(self._cli('--date', '2027-02-30').returncode, 2)
        self.assertEqual(self._cli('--date', 'soon').returncode, 2)
        res = self._cli(db=legacy_db_path())
        self.assertEqual(res.returncode, 2)
        self.assertIn('Refusing', res.stdout)
        root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
        server = os.path.join(root, 'server')
        env = {k: v for k, v in os.environ.items() if k != 'CSCD_DATABASE_PATH'}
        env['PYTHONPATH'] = server + os.pathsep + env.get('PYTHONPATH', '')
        no_config = subprocess.run([sys.executable, os.path.join(server, 'run_notifications.py')],
                                   capture_output=True, text=True, env=env, cwd=root, timeout=120)
        self.assertEqual(no_config.returncode, 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
