"""
Tests for the CSCD refinements:

  1. an approval that is Approved, Rejected or Expired stops carrying the Expedited flag and the
     Critical priority it got from it, while the expedite history is kept
  2. Edit Project (Legal Manager), with validation and activity logging
  3. explanations for the five project stages
  4/6/7. one Refresh button, one drawer upload button and one set of approval status labels
  5. one renewal rule for the dashboard count and the Deadlines card, and the follow-up wording

Isolated exactly like the other suites: importing verify_system creates a temporary directory and
points CSCD_DATABASE_PATH / CSCD_UPLOAD_FOLDER into it before the application is imported, every test
starts from a freshly seeded temporary database and "today" is pinned to 2026-11-18. The original
database, the development database and the real uploads folder are never opened.

Run:  python verify_refinements.py
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import os
import re
import unittest

import verify_system as vs  # noqa: F401  (must be imported first: it isolates the database)
from verify_workflow import WorkflowCase, EXEC_APPROVAL, iso

import app as app_module
import workflow
PROJECT_STATUSES = app_module.PROJECT_STATUSES

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
APP_JS = os.path.join(ROOT, 'client', 'static', 'js', 'app.js')

OPEN_STATUSES = ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review',
                 'Clarification Required')
ALL_STATUSES = OPEN_STATUSES + ('Approved', 'Rejected', 'Expired')


def read_app_js():
    with open(APP_JS, encoding='utf-8') as handle:
        return handle.read()


class RefinementCase(WorkflowCase):
    def prepare(self, status='Under Review'):
        """Approval 4 with every workflow gate satisfied, in the given status."""
        self.set(EXEC_APPROVAL, current_status=status, internal_review_status='Review Approved',
                 reference_number='REF-1', renewal_required=0, validity_expiry_date=iso(400),
                 official_deadline=iso(200), submission_date=iso(-5))

    def expedite(self, aid=EXEC_APPROVAL):
        res = self.admin.post(f'/api/approvals/{aid}/expedite', json={'reason': 'Board directive'})
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        return res.json['id']

    def requests(self, aid=EXEC_APPROVAL):
        return self.rows("SELECT * FROM expedite_requests WHERE approval_id = ? ORDER BY id", (aid,))

    def only_open(self, *keep):
        """Every approval except `keep` is parked as an untracked Draft so counts are predictable."""
        marks = ','.join('?' * len(keep)) or '0'
        self.execute(f"UPDATE approvals SET current_status = 'Draft', renewal_required = 0, renewal_due_date = NULL, "
                     f"validity_expiry_date = NULL, submission_date = NULL, expedited = 0 WHERE id NOT IN ({marks})", keep)


# ============================================================================
# 1. Expedite ends when the approval closes
# ============================================================================
class TestExpediteEndsOnClosure(RefinementCase):
    def test_01_approved_and_rejected_clear_the_flag_and_keep_the_history(self):
        for closing in ('Approved', 'Rejected'):
            with self.subTest(closing=closing):
                self.setUp()
                self.prepare('Under Review')
                rid = self.expedite()
                row = self.row(EXEC_APPROVAL)
                self.assertEqual((row['expedited'], row['priority']), (1, 'Critical'))
                res = self.move(self.manager, EXEC_APPROVAL, closing, remarks='Decision received')
                self.assertEqual(res.status_code, 200, res.get_data(as_text=True))

                row = self.row(EXEC_APPROVAL)
                self.assertEqual(row['current_status'], closing)
                self.assertEqual(row['expedited'], 0)
                self.assertNotEqual(row['priority'], 'Critical')
                self.assertEqual(row['priority'], 'Low')               # back to the dates (none within 30 days)
                self.assertEqual(row['base_priority'], 'Medium')       # the earlier choice is still kept
                self.assertTrue(row['expedited_at'], 'the date it was expedited is part of the history')

                req = self.one("SELECT * FROM expedite_requests WHERE id = ?", (rid,))
                self.assertEqual(req['status'], 'Approved')            # the request and its decision are untouched
                self.assertEqual(req['resulting_priority'], 'Critical')
                self.assertTrue(req['ended_at'])
                self.assertIn(closing, req['ended_reason'])
                self.assertEqual(req['previous_base_priority'], 'Medium')
                self.assertEqual(self.logs(EXEC_APPROVAL, 'EXPEDITE_APPROVED'), 1)
                self.assertEqual(self.logs(EXEC_APPROVAL, 'EXPEDITE_ENDED'), 1)

    def test_02_an_expired_approval_also_loses_the_flag(self):
        self.prepare('Under Review')
        rid = self.expedite()
        self.assertEqual(self.move(self.manager, EXEC_APPROVAL, 'Approved', remarks='ok').status_code, 200)
        # a later expiry has nothing left to end
        self.assertEqual(self.move(self.manager, EXEC_APPROVAL, 'Expired', remarks='lapsed').status_code, 200)
        row = self.row(EXEC_APPROVAL)
        self.assertEqual((row['current_status'], row['expedited']), ('Expired', 0))
        self.assertEqual(self.logs(EXEC_APPROVAL, 'EXPEDITE_ENDED'), 1)
        self.assertTrue(self.one("SELECT ended_at FROM expedite_requests WHERE id = ?", (rid,))['ended_at'])

    def test_03_a_legacy_flag_on_an_expired_approval_is_cleared_by_the_status_move(self):
        self.prepare('Approved')
        self.set(EXEC_APPROVAL, expedited=1, base_priority='Critical', priority='Critical',
                 expedited_at='2026-11-01 10:00:00')
        self.assertEqual(self.move(self.manager, EXEC_APPROVAL, 'Expired', remarks='lapsed').status_code, 200)
        row = self.row(EXEC_APPROVAL)
        self.assertEqual((row['expedited'], row['priority']), (0, 'Low'))      # never restored to Critical
        self.assertEqual(self.row(EXEC_APPROVAL)['expedited_at'], '2026-11-01 10:00:00')

    def test_04_the_api_no_longer_reports_it_as_expedited(self):
        self.prepare('Under Review')
        self.expedite()
        before = self.admin.get('/api/stats').json['kpis'].get('expedited_approvals')
        self.assertEqual(before, 1)
        self.move(self.manager, EXEC_APPROVAL, 'Rejected', remarks='Refused')
        state = self.exec.get(f'/api/approvals/{EXEC_APPROVAL}/expedite').json
        self.assertFalse(state['expedited'])
        self.assertEqual(len(state['requests']), 1)                            # history is still listed
        self.assertTrue(state['requests'][0]['ended_at'])
        item = next(a for a in self.admin.get('/api/approvals').json if a['id'] == EXEC_APPROVAL)
        self.assertEqual(item['expedited'], 0)
        self.assertNotEqual(item['priority'], 'Critical')
        self.assertEqual(self.admin.get('/api/stats').json['kpis'].get('expedited_approvals'), 0)

    def test_05_maintenance_cleans_legacy_closed_rows_and_is_idempotent(self):
        self.prepare('Approved')
        self.set(EXEC_APPROVAL, expedited=1, base_priority='Critical', priority='Critical')
        result = self.maintain()
        self.assertEqual(result.get('expedites_ended'), 1)
        row = self.row(EXEC_APPROVAL)
        self.assertEqual((row['expedited'], row['priority']), (0, 'Low'))
        logs = self.logs(EXEC_APPROVAL, 'EXPEDITE_ENDED')
        self.assertEqual(logs, 1)
        self.maintain()
        self.assertEqual(self.logs(EXEC_APPROVAL, 'EXPEDITE_ENDED'), logs)

    def test_06_open_approvals_keep_their_expedite(self):
        self.prepare('Under Review')
        self.expedite()
        self.assertEqual(self.move(self.manager, EXEC_APPROVAL, 'Clarification Required', remarks='query').status_code, 200)
        self.assertEqual(self.move(self.manager, EXEC_APPROVAL, 'Under Review', remarks='answered').status_code, 200)
        self.maintain()
        row = self.row(EXEC_APPROVAL)
        self.assertEqual((row['expedited'], row['priority']), (1, 'Critical'))
        self.assertEqual(self.logs(EXEC_APPROVAL, 'EXPEDITE_ENDED'), 0)

    def test_07_a_pending_request_is_cancelled_not_ended(self):
        self.prepare('Under Review')
        res = self.exec.post(f'/api/approvals/{EXEC_APPROVAL}/expedite', json={'reason': 'Hearing next week'})
        self.assertEqual(res.status_code, 201)
        self.move(self.manager, EXEC_APPROVAL, 'Approved', remarks='Granted')
        req = self.one("SELECT * FROM expedite_requests WHERE id = ?", (res.json['id'],))
        self.assertEqual(req['status'], 'Cancelled')
        self.assertEqual(self.logs(EXEC_APPROVAL, 'EXPEDITE_ENDED'), 0)

    def test_08_a_reopened_approval_can_be_expedited_again_and_history_accumulates(self):
        self.prepare('Under Review')
        first = self.expedite()
        self.assertEqual(self.move(self.manager, EXEC_APPROVAL, 'Rejected', remarks='Refused').status_code, 200)
        self.assertEqual(self.move(self.manager, EXEC_APPROVAL, 'Draft', remarks='Reopened to refile').status_code, 200)
        row = self.row(EXEC_APPROVAL)
        self.assertEqual((row['expedited'], row['priority']), (0, 'Low'))
        second = self.expedite()
        self.assertNotEqual(first, second)
        rows = self.requests()
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0]['ended_at'])
        self.assertIsNone(rows[1]['ended_at'])
        self.assertEqual(self.row(EXEC_APPROVAL)['expedited'], 1)

    def test_09_the_expedite_report_shows_when_it_ended(self):
        self.prepare('Under Review')
        self.expedite()
        self.move(self.manager, EXEC_APPROVAL, 'Rejected', remarks='Refused')
        report = self.admin.get('/api/reports/summary').json['expedite_report']
        self.assertTrue(report[0]['ended_at'])
        text = self.admin.get('/api/reports/export-csv?type=expedite_requests').get_data(as_text=True)
        self.assertIn('Expedite Ended', text.splitlines()[0])


# ============================================================================
# 2 and 3. Edit Project and the project stages
# ============================================================================
class TestEditProject(RefinementCase):
    PID = 1

    def project(self, pid=None):
        return self.one("SELECT * FROM projects WHERE id = ?", (pid or self.PID,))

    def put(self, client, body, pid=None):
        return client.put(f'/api/projects/{pid or self.PID}', json=body)

    def other_stage(self):
        return next(s for s in PROJECT_STATUSES if s != self.project()['status'])

    def test_01_only_legal_manager_may_edit(self):
        stage = self.other_stage()
        for client, allowed in ((self.admin, True), (self.manager, True), (self.exec, False)):
            before = self.project()['status']
            res = self.put(client, {'status': stage})
            self.assertEqual(res.status_code, 200 if allowed else 403, res.get_data(as_text=True))
            if not allowed:
                self.assertEqual(self.project()['status'], before)
            else:
                self.execute("UPDATE projects SET status = ? WHERE id = ?", (before, self.PID))
        self.assertEqual(self.anonymous().put(f'/api/projects/{self.PID}', json={'status': stage}).status_code, 401)

    def test_02_a_stage_change_is_saved_logged_and_audited(self):
        old = self.project()['status']
        new = self.other_stage()
        res = self.put(self.manager, {'status': new})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertEqual(res.json['changed'], ['status'])
        self.assertEqual(res.json['project']['status'], new)
        self.assertEqual(self.project()['status'], new)
        log = self.one("SELECT * FROM activity_logs WHERE project_id = ? AND action_type = 'PROJECT_STAGE_CHANGED'", (self.PID,))
        self.assertEqual((log['old_value'], log['new_value']), (old, new))
        self.assertEqual(log['user_role'], 'Legal Manager')
        self.assertIsNone(log['approval_id'])
        audit = self.one("SELECT * FROM audit_events WHERE project_id = ? AND action_type = 'PROJECT_STAGE_CHANGED'", (self.PID,))
        self.assertEqual((audit['category'], audit['old_value'], audit['new_value']), ('PROJECT', old, new))
        # and it shows in the project's own history and the audit screen
        profile = self.admin.get(f'/api/projects/{self.PID}').json
        self.assertIn('PROJECT_STAGE_CHANGED', [a['action_type'] for a in profile['activities']])
        events = self.admin.get('/api/audit?category=PROJECT').json
        self.assertTrue(any(e['action_type'] == 'PROJECT_STAGE_CHANGED' for e in events['events']))

    def test_03_an_unknown_stage_is_refused_and_nothing_changes(self):
        before = self.project()
        logs = self.count("SELECT COUNT(*) FROM activity_logs")
        for bad in ('Construction', 'planning', '', None, 3, 'Handover ; DROP TABLE projects'):
            res = self.put(self.admin, {'status': bad})
            self.assertEqual(res.status_code, 400, f'{bad!r}: {res.get_data(as_text=True)}')
            self.assertIn('status', res.json['field_errors'])
        self.assertEqual(tuple(self.project()), tuple(before))
        self.assertEqual(self.count("SELECT COUNT(*) FROM activity_logs"), logs)

    def test_04_every_one_of_the_five_stages_can_be_set(self):
        self.assertEqual(len(PROJECT_STATUSES), 5)
        for stage in PROJECT_STATUSES:
            self.execute("UPDATE projects SET status = ? WHERE id = ?",
                         (next(s for s in PROJECT_STATUSES if s != stage), self.PID))
            self.assertEqual(self.put(self.admin, {'status': stage}).status_code, 200, stage)
            self.assertEqual(self.project()['status'], stage)

    def test_05_other_fields_are_validated(self):
        before = tuple(self.project())
        for body, field in (({'name': '   '}, 'name'), ({'location': ''}, 'location'), ({'project_manager': ''}, 'project_manager'),
                            ({'start_date': 'not-a-date'}, 'start_date'),
                            ({'start_date': '2026-05-01', 'estimated_completion': '2026-01-01'}, 'estimated_completion')):
            res = self.put(self.admin, body)
            self.assertEqual(res.status_code, 400, f'{body}: {res.get_data(as_text=True)}')
            self.assertIn(field, res.json['field_errors'], body)
        self.assertEqual(tuple(self.project()), before)

    def test_06_unknown_fields_and_a_changed_code_are_refused(self):
        before = tuple(self.project())
        for body in ({'code': 'PRJ-NEW-001'}, {'id': 99}, {'created_at': '2000-01-01'}, {'is_admin': True}):
            res = self.put(self.admin, {**body, 'status': self.other_stage()})
            self.assertEqual(res.status_code, 400, f'{body}: {res.get_data(as_text=True)}')
        self.assertEqual(tuple(self.project()), before)
        # sending the code it already has is fine
        res = self.put(self.admin, {'code': self.project()['code'], 'status': self.other_stage()})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.put(self.admin, ['status']).status_code, 400)       # not an object

    def test_07_duplicates_are_refused_with_409(self):
        other = self.project(2)
        res = self.put(self.admin, {'name': other['name'], 'location': other['location']})
        self.assertEqual(res.status_code, 409, res.get_data(as_text=True))
        self.assertEqual(self.project()['name'] == other['name'], False)
        self.execute("UPDATE projects SET rera_number = 'RERA-DUP-1' WHERE id = 2")
        res = self.put(self.admin, {'rera_number': 'rera-dup-1'})
        self.assertEqual(res.status_code, 409, res.get_data(as_text=True))
        self.assertIn('rera_number', res.json['field_errors'])

    def test_08_editing_other_fields_is_logged_with_old_and_new_values(self):
        old_name = self.project()['name']
        res = self.put(self.admin, {'name': 'Renamed Towers', 'project_manager': 'Asha Verma'})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertEqual(sorted(res.json['changed']), ['name', 'project_manager'])
        log = self.one("SELECT * FROM activity_logs WHERE project_id = ? AND action_type = 'RECORD_UPDATED' ORDER BY id DESC", (self.PID,))
        self.assertIn(old_name[:20], log['details'])
        self.assertIn('Renamed Towers', log['details'])
        self.assertEqual(self.count("SELECT COUNT(*) FROM activity_logs WHERE project_id = ? AND action_type = 'PROJECT_STAGE_CHANGED'",
                                    (self.PID,)), 0)
        self.assertEqual(self.project()['name'], 'Renamed Towers')

    def test_09_a_stage_and_other_changes_together_write_both_entries(self):
        res = self.put(self.admin, {'status': self.other_stage(), 'description': 'Updated scope'})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.count("SELECT COUNT(*) FROM activity_logs WHERE project_id = ? AND action_type = 'PROJECT_STAGE_CHANGED'", (self.PID,)), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM activity_logs WHERE project_id = ? AND action_type = 'RECORD_UPDATED'", (self.PID,)), 1)

    def test_10_saving_without_changes_is_a_harmless_no_op(self):
        before = tuple(self.project())
        logs = self.count("SELECT COUNT(*) FROM activity_logs")
        res = self.put(self.admin, {'status': self.project()['status'], 'name': self.project()['name']})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json['changed'], [])
        self.assertEqual(tuple(self.project()), before)
        self.assertEqual(self.count("SELECT COUNT(*) FROM activity_logs"), logs)

    def test_11_an_old_record_that_breaks_todays_rules_does_not_block_other_edits(self):
        self.execute("UPDATE projects SET start_date = 'sometime', estimated_completion = NULL WHERE id = ?", (self.PID,))
        res = self.put(self.admin, {'status': self.other_stage()})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        # but sending the bad value again is still caught
        self.assertEqual(self.put(self.admin, {'start_date': 'sometime'}).status_code, 400)

    def test_12_a_missing_project_is_a_404_and_other_projects_are_untouched(self):
        self.assertEqual(self.put(self.admin, {'status': 'Handover'}, pid=9999).status_code, 404)
        other = tuple(self.project(2))
        self.put(self.admin, {'status': self.other_stage()})
        self.assertEqual(tuple(self.project(2)), other)

    def test_13_editing_a_project_leaves_its_approvals_and_documents_alone(self):
        before = self.snapshot()
        self.put(self.admin, {'status': self.other_stage(), 'name': 'Renamed Towers'})
        after = self.snapshot()
        for table in ('approvals', 'documents', 'expedite_requests', 'renewals'):
            self.assertEqual(before[table], after[table], table)


class TestStageExplanations(unittest.TestCase):
    def test_01_the_backend_explains_all_five_stages(self):
        meanings = app_module.PROJECT_STAGE_MEANINGS
        self.assertEqual(list(meanings), list(PROJECT_STATUSES))
        self.assertEqual(len(meanings), 5)
        for stage, text in meanings.items():
            self.assertGreater(len(text.split()), 5, stage)

    def test_02_the_screen_uses_the_same_five_stages_and_text(self):
        src = read_app_js()
        block = re.search(r'const PROJECT_STAGE_INFO = \{(.*?)\n\};', src, re.S)
        self.assertIsNotNone(block, 'PROJECT_STAGE_INFO is missing from app.js')
        pairs = re.findall(r"""['"]?([A-Za-z ]+?)['"]?:\s*(['"])(.*?)\2\s*,?\s*(?:\n|$)""", block.group(1))
        found = {k.strip(): v for k, _, v in pairs}
        self.assertEqual(list(found), list(PROJECT_STATUSES))
        for stage, text in found.items():
            self.assertEqual(text, app_module.PROJECT_STAGE_MEANINGS[stage], stage)


# ============================================================================
# 5. One renewal rule, one follow-up rule
# ============================================================================
class TestRenewalAndFollowUpCounts(RefinementCase):
    def deadlines(self, client=None):
        res = (client or self.admin).get('/api/deadlines')
        self.assertEqual(res.status_code, 200)
        return res.json

    def stats(self):
        return self.admin.get('/api/stats').json

    def test_01_the_rule_in_one_place(self):
        today = workflow.parse_date(iso(0))
        row = lambda **kw: {'current_status': 'Approved', 'renewal_required': 1, 'renewal_due_date': None,
                            'validity_expiry_date': None, **kw}
        self.assertIsNone(workflow.renewal_watch(row(validity_expiry_date=iso(91)), today))
        self.assertEqual(workflow.renewal_watch(row(validity_expiry_date=iso(90)), today)['days_left'], 90)
        self.assertEqual(workflow.renewal_watch(row(validity_expiry_date=iso(-3)), today)['days_left'], -3)
        self.assertIsNone(workflow.renewal_watch(row(validity_expiry_date=iso(10), renewal_required=0), today))
        self.assertIsNone(workflow.renewal_watch(row(), today))                                  # no dates at all
        self.assertIsNone(workflow.renewal_watch(row(validity_expiry_date='garbage'), today))
        for status in OPEN_STATUSES + ('Rejected',):
            self.assertIsNone(workflow.renewal_watch(row(current_status=status, validity_expiry_date=iso(10)), today), status)
        self.assertTrue(workflow.renewal_watch(row(current_status='Expired'), today)['expired'])
        # the earlier of the two dates drives the countdown, and a filed renewal retires its due date
        both = row(renewal_due_date=iso(20), validity_expiry_date=iso(60))
        self.assertEqual(workflow.renewal_watch(both, today)['basis'], 'renewal_due_date')
        self.assertEqual(workflow.renewal_watch(both, today, renewal_filed=True)['basis'], 'validity_expiry_date')

    def test_02_dashboard_and_deadlines_always_agree(self):
        self.only_open(5, 6, 7, 8, 9, 10, 11, 12)
        cases = {
            5: dict(current_status='Approved', renewal_required=1, validity_expiry_date=iso(90)),     # in
            6: dict(current_status='Approved', renewal_required=1, validity_expiry_date=iso(91)),     # out: beyond 90 days
            7: dict(current_status='Approved', renewal_required=1, validity_expiry_date=iso(-3)),     # in: already passed
            8: dict(current_status='Approved', renewal_required=0, validity_expiry_date=iso(10)),     # out: renewal not tracked
            9: dict(current_status='Rejected', renewal_required=1, validity_expiry_date=iso(10)),     # out
            10: dict(current_status='Expired', renewal_required=0, validity_expiry_date=iso(-40)),    # in: always
            11: dict(current_status='Under Review', renewal_required=1, validity_expiry_date=iso(10)),   # out
            12: dict(current_status='Approved', renewal_required=1, renewal_due_date=iso(30), validity_expiry_date=iso(300)),  # in
        }
        for aid, fields in cases.items():
            self.set(aid, **fields)
        data = self.deadlines()
        ids = {item['id'] for item in data['renewals_due']}
        self.assertEqual(ids, {5, 7, 10, 12})
        self.assertEqual(data['summary']['total_renewals_due'], 4)
        self.assertEqual(self.stats()['kpis']['renewals_due'], 4)
        self.assertEqual(data['renewal_window_days'], 90)
        for item in data['renewals_due']:
            self.assertIn('days_to_expiry', item)
            self.assertIn('renewal_basis', item)
        by_id = {item['id']: item for item in data['renewals_due']}
        self.assertEqual(by_id[12]['renewal_basis'], 'renewal_due_date')
        self.assertEqual(by_id[12]['days_to_expiry'], 30)
        self.assertEqual(by_id[7]['days_to_expiry'], -3)

    def test_03_the_dashboard_equals_the_deadlines_card_on_the_seeded_data(self):
        data = self.deadlines()
        self.assertEqual(self.stats()['kpis']['renewals_due'], data['summary']['total_renewals_due'])
        self.assertEqual(len(data['renewals_due']), data['summary']['total_renewals_due'])

    def test_04_follow_up_threshold_is_25_days_and_labelled_by_the_api(self):
        self.only_open(5, 6, 7, 8, 9)
        self.set(5, current_status='Submitted', submission_date=iso(-25))        # in: exactly 25 days
        self.set(6, current_status='Under Review', submission_date=iso(-24))     # out
        self.set(7, current_status='Clarification Required', submission_date=iso(-60))   # in
        self.set(8, current_status='Draft', submission_date=iso(-90))            # out: never submitted
        self.set(9, current_status='Approved', submission_date=iso(-90))         # out: decided
        data = self.deadlines()
        self.assertEqual(data['followup_days'], 25)
        self.assertEqual({a['id'] for a in data['awaiting_followup']}, {5, 7})
        self.assertEqual(data['summary']['total_followup_needed'], 2)
        self.assertEqual(workflow.FOLLOWUP_DAYS, 25)

    def test_05_the_cards_do_not_hard_code_the_thresholds(self):
        src = read_app_js()
        self.assertIn('Follow-up (${followupDays}+d)', src)
        self.assertIn('Renewals (${renewalDays}d)', src)
        self.assertIn('deadlines.followup_days', src)
        self.assertIn('deadlines.renewal_window_days', src)
        for stale in ('Awaiting Follow-up (30', '30+ days', 'Awaiting Response', 'Renewals (60', 'Renewals (30'):
            self.assertNotIn(stale, src, stale)


# ============================================================================
# 4, 6, 7. Labels and buttons on the screen
# ============================================================================
class TestInterfaceLabels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = read_app_js()

    def test_01_refresh_buttons_are_one_component_with_one_label(self):
        self.assertIn('function RefreshButton', self.src)
        for old in ('Sync Stats', 'Sync Workload', 'Sync Now', 'Sync Data', '>Sync<', '>\n                Sync\n'):
            self.assertNotIn(old, self.src, old)
        self.assertGreaterEqual(self.src.count('<RefreshButton'), 5)     # Overview, All Approvals, My Assigned, Documents, Deadlines
        self.assertIn('Refreshing...', self.src)

    def test_02_the_drawer_has_one_upload_button_called_upload_document(self):
        self.assertNotIn('Upload Supporting Doc', self.src)
        self.assertEqual(self.src.count('data-testid="drawer-upload-document"'), 1)
        button = re.search(r'data-testid="drawer-upload-document".*?</button>', self.src, re.S).group(0)
        self.assertIn('Upload', button)
        self.assertNotIn('Upload Supporting Doc', button)

    def test_03_status_labels_are_the_official_nine_everywhere(self):
        # comments may mention the old words (to say they are retired); only real code and text count
        code = '\n'.join(line for line in self.src.splitlines() if not line.strip().startswith('//'))
        for old in ('Docs Pending', 'Approved NOCs', 'Rejected / Shortfall', 'Pending Docs', 'Awaiting Docs'):
            self.assertNotIn(old, code, old)
        block = re.search(r'const APPROVAL_STATUSES = \[(.*?)\];', self.src, re.S)
        self.assertIsNotNone(block)
        names = re.findall(r"'([^']+)'", block.group(1))
        self.assertEqual(names, list(ALL_STATUSES))
        self.assertEqual(names, [
            'Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review',
            'Clarification Required', 'Approved', 'Rejected', 'Expired'])
        # the pipeline tracker starts with the main submission path; later stops unlock as reached
        builder = re.search(r'function buildWorkflowStages\(.*?\n}\n', self.src, re.S)
        self.assertIsNotNone(builder, 'the pipeline tracker must build its steps in buildWorkflowStages')
        for stage in ("add('Submitted'", "add('Under Review'", "add('Approved', 'Sanctioned'",
                      "add('Renewal'", "add('Renewed'"):
            self.assertIn(stage, builder.group(0))

    def test_04_open_and_closed_groups_are_defined_once(self):
        self.assertEqual(self.src.count('const CLOSED_STATUSES'), 1)
        self.assertIn("['Approved', 'Rejected', 'Expired']", re.search(r'const CLOSED_STATUSES = .*', self.src).group(0))
        self.assertNotIn("['Approved','Rejected','Expired'].includes", self.src)
        self.assertNotIn("['Approved', 'Rejected', 'Expired'].includes", self.src)

    def test_05_the_edit_project_screens_exist(self):
        self.assertIn('data-testid="edit-project"', self.src)
        self.assertIn('Save Changes', self.src)
        self.assertIn('function CreateProjectModal({ onClose, onSuccess, currentUser, project = null })', self.src)
        self.assertIn('canEditProject', self.src)
        self.assertIn('onEditProject={canEditProject(currentUser)', self.src)
        self.assertIn('Project Stage', self.src)

    def test_06_the_stage_guide_and_ended_expedite_note_exist(self):
        for marker in ('project-stage-guide', 'stage-meaning', 'expedite-ended-note'):
            self.assertIn(marker, self.src, marker)


class TestRolesAndExportsUnchanged(RefinementCase):
    def test_01_managers_may_view_and_export_reports(self):
        for client in (self.admin, self.manager):
            self.assertEqual(client.get('/api/reports/summary').status_code, 200)
            for report in ('all_approvals', 'expedite_requests', 'renewal_cycles'):
                self.assertEqual(client.get(f'/api/reports/export-csv?type={report}').status_code, 200, report)
        self.assertEqual(self.exec.get('/api/reports/summary').status_code, 403)
        self.assertEqual(self.exec.get('/api/reports/export-csv?type=all_approvals').status_code, 403)
        self.assertEqual(self.anonymous().get('/api/reports/summary').status_code, 401)

    def test_02_executive_cannot_edit_projects_or_end_an_expedite_by_hand(self):
        self.assertEqual(self.exec.put('/api/projects/1', json={'status': 'Handover'}).status_code, 403)
        self.assertEqual(self.anonymous().put('/api/projects/1', json={'status': 'Handover'}).status_code, 401)


if __name__ == '__main__':
    unittest.main(verbosity=2)
