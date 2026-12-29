"""
Tests for the approval workflow, priority escalation, expedite requests, renewal management and
regulatory date tracking.

Isolated exactly like verify_auth.py / verify_system.py: importing them creates a temporary
directory and points CSCD_DATABASE_PATH / CSCD_UPLOAD_FOLDER into it before the application is
imported. Every test starts from a freshly seeded temporary database (with throwaway account
passwords) and "today" is pinned to 2026-11-18. The original database, the development database
and the real uploads folder are never opened.

Seeded approvals the tests rely on (assigned user ids: 3 = the Legal Executive account)
    4  Under Review, Medium, deadline 2026-12-20, assigned to the executive, one document
    6  Ready for Submission, review signed off, one document
    7  Approved with renewal tracking (due 2030-03-19, expiry 2030-06-19), executive, one document
    8  Submitted, deadline 2026-11-20, executive, one document
    13 Under Review, High, deadline 2026-11-22 (4 days away: escalates to Critical)
    14 Documents Pending, Medium, deadline 2026-12-15, executive
    16 Rejected, executive
    17 Draft, no documents
    18 Expired (validity 2026-10-14), executive, one document
    2  Approved, someone else's (assigned to user 4)

Run:  python verify_workflow.py
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import json
import sqlite3
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import verify_system as vs
from verify_auth import AuthTestCase, EXEC_ID, EXEC_NAME, _db
import mail

import workflow
from database import get_db_connection
from notifications import plan_notifications

TODAY = date(2026, 11, 18)
OTHER_USER_APPROVAL = 2          # assigned to somebody else
EXEC_APPROVAL = 4                # assigned to the executive


def iso(days):
    """The date `days` from the pinned today, as YYYY-MM-DD."""
    return (TODAY + timedelta(days=days)).isoformat()


class WorkflowCase(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.manager = self.as_user('legal_manager')
        self.admin = self.as_user('admin')
        self.exec = self.as_user('legal_exec')

    # -- database helpers (always the isolated temporary database) ----------------
    def row(self, approval_id):
        return self.one("SELECT * FROM approvals WHERE id = ?", (approval_id,))

    def set(self, approval_id, **columns):
        sets = ', '.join(f"{c} = ?" for c in columns)
        self.execute(f"UPDATE approvals SET {sets} WHERE id = ?", (*columns.values(), approval_id))

    def rows(self, sql, params=()):
        conn = _db()
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def count(self, sql, params=()):
        return self.one(sql, params)[0]

    def logs(self, approval_id, action=None):
        if action:
            return self.count("SELECT COUNT(*) FROM activity_logs WHERE approval_id = ? AND action_type = ?", (approval_id, action))
        return self.count("SELECT COUNT(*) FROM activity_logs WHERE approval_id = ?", (approval_id,))

    def user_id(self, username):
        return self.one("SELECT id FROM users WHERE username = ?", (username,))['id']

    def snapshot(self):
        """Everything the workflow could touch, for 'nothing changed' assertions."""
        conn = _db()
        try:
            out = {}
            for table in ('approvals', 'activity_logs', 'notifications', 'expedite_requests', 'renewals',
                          'approval_reviews', 'verified_deadlines', 'documents'):
                out[table] = [tuple(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()]
            return out
        finally:
            conn.close()

    def maintain(self, today=TODAY):
        conn = get_db_connection()
        try:
            return workflow.run_maintenance(conn, today, force=True)
        finally:
            conn.close()

    def move(self, client, approval_id, new_status, **fields):
        payload = {'new_status': new_status, **fields}
        # Approving always enables renewal tracking and needs certificate dates.
        if new_status == 'Approved':
            payload.setdefault('certificate_issue_date', iso(-10))
            payload.setdefault('validity_expiry_date', fields.get('validity_expiry_date') or iso(400))
            payload.setdefault('authority_lead_period', 90)
            payload.setdefault('authority_lead_unit', 'days')
        return client.patch(f'/api/approvals/{approval_id}/status', json=payload)

    def upload(self, client, approval_id, name='proof.pdf', **fields):
        project_id = self.row(approval_id)['project_id']
        if 'renewal_id' in fields:
            fields.setdefault('category', '')      # like the browser: leave it empty, the server picks Renewal Documents
        return vs.post_document(client, vs.make_pdf(name), name, project_id=project_id,
                                approval_id=approval_id, title=f'Doc {name}', **fields)

    def notifications(self, approval_id=None, user_id=None, like=None):
        sql, params = "SELECT * FROM notifications WHERE 1=1", []
        if approval_id is not None:
            sql += " AND approval_id = ?"
            params.append(approval_id)
        if user_id is not None:
            sql += " AND recipient_user_id = ?"
            params.append(user_id)
        if like:
            sql += " AND title LIKE ?"
            params.append(like)
        conn = _db()
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()


# ============================================================================
# Workflow transitions and gates
# ============================================================================
class TestTransitions(WorkflowCase):
    # Written out in full on purpose: this is the rule table, not a copy of the code under test.
    LEGAL = {
        'Draft': {'Ready for Submission', 'Submitted'},
        'Documents Pending': {'Ready for Submission', 'Submitted'},
        'Ready for Submission': {'Submitted', 'Under Review'},
        'Submitted': {'Under Review', 'Clarification Required', 'Approved', 'Rejected'},
        'Under Review': {'Clarification Required', 'Approved', 'Rejected'},
        'Clarification Required': {'Under Review', 'Submitted', 'Approved', 'Rejected'},
        'Approved': {'Expired'},
        'Rejected': set(),            # a manager may additionally reopen it to Draft
        'Expired': set(),
    }
    STATUSES = list(LEGAL)

    def _prepare(self, status):
        """Approval 4 with every gate satisfied, in the given status."""
        self.set(EXEC_APPROVAL, current_status=status, internal_review_status='Review Approved',
                 reference_number='REF-1', renewal_required=0, validity_expiry_date=iso(400),
                 certificate_issue_date=iso(-10), authority_lead_period=90, authority_lead_unit='days',
                 official_deadline=iso(200), submission_date=iso(-5))

    def test_01_every_status_pair_is_decided_by_the_rule_table(self):
        checked = 0
        for old in self.STATUSES:
            for new in self.STATUSES:
                with self.subTest(old=old, new=new):
                    self._prepare(old)
                    res = self.move(self.manager, EXEC_APPROVAL, new, remarks='because')
                    legal = new in self.LEGAL[old] or (old == 'Rejected' and new == 'Draft')
                    self.assertEqual(res.status_code, 200 if legal else 409, res.get_data(as_text=True))
                    if legal:
                        self.assertEqual(self.row(EXEC_APPROVAL)['current_status'], new)
                    else:
                        self.assertEqual(self.row(EXEC_APPROVAL)['current_status'], old)
                    checked += 1
        self.assertEqual(checked, 81)

    def test_02_executive_gets_the_same_table_without_reopening_rejected(self):
        for old, new, expected in [('Draft', 'Submitted', 200), ('Rejected', 'Draft', 409),
                                   ('Approved', 'Under Review', 409), ('Under Review', 'Approved', 200)]:
            self._prepare(old)
            res = self.move(self.exec, EXEC_APPROVAL, new, remarks='x')
            self.assertEqual(res.status_code, expected, f'{old}->{new}: {res.get_data(as_text=True)}')

    def test_03_ready_for_submission_needs_a_document(self):
        self.assertEqual(self.count("SELECT COUNT(*) FROM documents WHERE approval_id = 17"), 0)
        res = self.move(self.manager, 17, 'Ready for Submission')
        self.assertEqual(res.status_code, 409)
        self.assertIn('document', res.json['error'].lower())
        self.assertEqual(self.row(17)['current_status'], 'Draft')
        self.assertEqual(self.upload(self.manager, 17).status_code, 201)
        self.assertEqual(self.move(self.manager, 17, 'Ready for Submission').status_code, 200)

    def test_04_submitting_needs_the_internal_review_signed_off(self):
        for review in ('None', 'Pending Review', 'Changes Requested'):
            self.set(6, internal_review_status=review, submission_date=None)
            res = self.move(self.manager, 6, 'Submitted')
            self.assertEqual(res.status_code, 409, review)
            self.assertEqual(self.row(6)['current_status'], 'Ready for Submission')
        self.set(6, internal_review_status='Review Approved')
        res = self.move(self.manager, 6, 'Submitted')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.row(6)['submission_date'], TODAY.isoformat())   # filed today by default

    def test_04b_successful_submit_emails_after_commit(self):
        """Submitted mail is triggered only after the status transaction commits."""
        with patch.object(mail, 'notify_submission_after_commit') as notify:
            res = self.move(self.manager, 6, 'Submitted')
            self.assertEqual(res.status_code, 200)
            notify.assert_called_once_with(6)
        self.assertEqual(self.row(6)['current_status'], 'Submitted')

    def test_04c_submit_email_failure_does_not_rollback_status(self):
        with patch.object(mail, 'notify_submission_after_commit', side_effect=RuntimeError('smtp down')):
            res = self.move(self.manager, 6, 'Submitted')
            self.assertEqual(res.status_code, 200)
        self.assertEqual(self.row(6)['current_status'], 'Submitted')

    def test_04d_blocked_submit_does_not_email(self):
        self.set(6, internal_review_status='None')
        with patch.object(mail, 'notify_submission_after_commit') as notify:
            res = self.move(self.manager, 6, 'Submitted')
            self.assertEqual(res.status_code, 409)
            notify.assert_not_called()
        self.assertEqual(self.row(6)['current_status'], 'Ready for Submission')

    def test_04e_non_submitted_status_does_not_email(self):
        with patch.object(mail, 'notify_submission_after_commit') as notify:
            res = self.move(self.manager, 8, 'Under Review')
            self.assertEqual(res.status_code, 200)
            notify.assert_not_called()
        self.assertEqual(self.row(8)['current_status'], 'Under Review')

    def _approve_fields(self, **extra):
        """Minimum renewal-setup fields required when moving to Approved."""
        body = {
            'certificate_issue_date': iso(-10),
            'validity_expiry_date': iso(400),
            'authority_lead_period': 90,
            'authority_lead_unit': 'days',
        }
        body.update(extra)
        return body

    def test_05_approving_needs_reference_and_for_renewal_a_future_validity_date(self):
        # Approved also requires a linked document + manager review sign-off + certificate dates.
        self.set(8, reference_number='', renewal_required=0, internal_review_status='Review Approved',
                 validity_expiry_date=None, certificate_issue_date=None, authority_lead_period=None)
        res = self.move(self.manager, 8, 'Approved', **self._approve_fields())
        self.assertEqual(res.status_code, 400)
        self.assertIn('reference', res.json['error'].lower())
        self.assertEqual(
            self.move(self.manager, 8, 'Approved', reference_number='  AUTH/77  ', **self._approve_fields()).status_code,
            200)
        self.assertEqual(self.row(8)['reference_number'], 'AUTH/77')
        self.assertEqual(self.row(8)['renewal_required'], 1)

        self.set(15, renewal_required=0, validity_expiry_date=None, reference_number='R-15',
                 internal_review_status='Review Approved', certificate_issue_date=None, authority_lead_period=None)
        if self.count("SELECT COUNT(*) FROM documents WHERE approval_id = 15") == 0:
            self.assertEqual(self.upload(self.manager, 15).status_code, 201)
        res = self.move(self.manager, 15, 'Approved', certificate_issue_date=iso(-5),
                        authority_lead_period=90, validity_expiry_date=None)
        self.assertEqual(res.status_code, 400)
        self.assertIn('validity', res.json['error'].lower())
        past = self.move(self.manager, 15, 'Approved', certificate_issue_date=iso(-5),
                         validity_expiry_date='2020-01-01', authority_lead_period=90)
        self.assertEqual(past.status_code, 400)
        self.assertIn('past', past.json['error'].lower())
        self.assertEqual(self.row(15)['current_status'], 'Submitted')
        self.assertEqual(
            self.move(self.manager, 15, 'Approved', certificate_issue_date=iso(-5),
                      validity_expiry_date='2030-01-01', authority_lead_period=90).status_code,
            200)
        self.assertEqual(self.row(15)['validity_expiry_date'], '2030-01-01')

    def test_05b_approving_needs_document_and_manager_signoff(self):
        self.set(8, reference_number='AUTH/8', renewal_required=0, internal_review_status='None')
        blocked = self.move(self.manager, 8, 'Approved', **self._approve_fields())
        self.assertEqual(blocked.status_code, 409)
        self.assertIn('sign-off', blocked.json['error'].lower())
        self.set(17, reference_number='AUTH/17', renewal_required=0, internal_review_status='Review Approved',
                 current_status='Under Review')
        no_doc = self.move(self.manager, 17, 'Approved', **self._approve_fields())
        self.assertEqual(no_doc.status_code, 409)
        self.assertIn('document', no_doc.json['error'].lower())

    def test_06_remarks_are_required_for_clarification_rejection_and_reopening(self):
        for target in ('Clarification Required', 'Rejected'):
            res = self.move(self.manager, 8, target)
            self.assertEqual(res.status_code, 400, target)
            res = self.move(self.manager, 8, target, remarks='   ')
            self.assertEqual(res.status_code, 400, target)
            self.assertEqual(self.row(8)['current_status'], 'Submitted')
        self.assertEqual(self.move(self.manager, 8, 'Rejected', remarks='Fails the setback rule').status_code, 200)
        # reopening: remarks needed, only Legal Manager
        self.assertEqual(self.move(self.manager, 8, 'Draft').status_code, 400)
        self.assertEqual(self.move(self.exec, 8, 'Draft', remarks='please').status_code, 409)
        self.assertEqual(self.move(self.manager, 8, 'Draft', remarks='Revised drawings').status_code, 200)
        self.assertEqual(self.row(8)['current_status'], 'Draft')
        self.assertEqual(self.move(self.manager, 16, 'Under Review', remarks='x').status_code, 409)

    def test_07_expired_certificates_come_back_only_through_a_renewal(self):
        res = self.move(self.manager, 18, 'Approved', remarks='x', validity_expiry_date=iso(500))
        self.assertEqual(res.status_code, 409)
        self.assertIn('renewal', res.json['error'].lower())
        self.assertEqual(self.row(18)['current_status'], 'Expired')

    def test_08_same_status_and_unknown_status_are_refused(self):
        self.assertEqual(self.move(self.manager, 8, 'Submitted').status_code, 409)
        self.assertEqual(self.move(self.manager, 8, 'Bogus').status_code, 400)
        self.assertEqual(self.move(self.manager, 8, None).status_code, 400)

    def test_09_a_refused_move_changes_nothing(self):
        before = self.snapshot()
        for client, aid, status, extra in [
            (self.manager, 8, 'Draft', {}), (self.manager, 8, 'Rejected', {}),
            (self.manager, 17, 'Ready for Submission', {}), (self.manager, 6, 'Approved', {}),
        ]:
            res = self.move(client, aid, status, **extra)
            self.assertIn(res.status_code, (400, 409))
        self.assertEqual(self.snapshot(), before)

    def test_10_workflow_endpoint_describes_the_allowed_moves(self):
        data = self.exec.get('/api/approvals/17/workflow').json
        self.assertEqual(data['current_status'], 'Draft')
        by = {t['status']: t for t in data['transitions']}
        self.assertNotIn('Draft', by)
        self.assertTrue(by['Ready for Submission']['allowed'])
        self.assertIn('document', by['Ready for Submission']['blocked_reason'].lower())
        self.assertFalse(by['Documents Pending']['allowed'])
        self.assertTrue(by['Submitted']['allowed'])
        self.assertIn('review', (by['Submitted']['blocked_reason'] or '').lower())
        self.assertFalse(by['Approved']['allowed'])
        rejected = self.manager.get('/api/approvals/16/workflow').json
        self.assertTrue({t['status']: t for t in rejected['transitions']}['Draft']['allowed'])
        self.assertIn('remarks', {t['status']: t for t in rejected['transitions']}['Draft']['requires'])
        exec_view = self.exec.get('/api/approvals/16/workflow').json
        self.assertFalse({t['status']: t for t in exec_view['transitions']}['Draft']['allowed'])
        # Legal Executive cannot reopen a rejected approval they do not own.
        res = self.exec.get('/api/approvals/16/workflow')
        self.assertEqual(res.status_code, 200)
        self.assertFalse({t['status']: t for t in res.json['transitions']}['Draft']['allowed'])
        self.assertEqual(self.exec.get('/api/approvals/9999/workflow').status_code, 404)

    def test_11_status_changes_are_logged_with_the_signed_in_user(self):
        before = self.logs(8, 'STATUS_CHANGE')
        self.assertEqual(self.move(self.exec, 8, 'Under Review', remarks='Reviewer assigned').status_code, 200)
        self.assertEqual(self.logs(8, 'STATUS_CHANGE'), before + 1)
        log = self.one("SELECT * FROM activity_logs WHERE approval_id = 8 AND action_type = 'STATUS_CHANGE' ORDER BY id DESC")
        self.assertEqual((log['user_name'], log['old_value'], log['new_value']), (EXEC_NAME, 'Submitted', 'Under Review'))

    def test_12_who_may_change_status(self):
        self.assertEqual(self.move(self.exec, OTHER_USER_APPROVAL, 'Expired').status_code, 403)
        self.assertEqual(self.anonymous().patch('/api/approvals/8/status', json={'new_status': 'Under Review'}).status_code, 401)
        self.assertEqual(self.move(self.admin, 8, 'Under Review').status_code, 200)

    def test_13_date_changes_are_logged_with_old_and_new_values(self):
        self.assertEqual(self.logs(8, 'DATES_CHANGED'), 0)
        res = self.move(self.manager, 8, 'Under Review', official_deadline='2026-12-31')
        self.assertEqual(res.status_code, 200)
        log = self.one("SELECT details, user_name FROM activity_logs WHERE approval_id = 8 AND action_type = 'DATES_CHANGED'")
        self.assertIn('2026-11-20 -> 2026-12-31', log['details'])
        manager_name = self.one("SELECT name FROM users WHERE username = 'legal_manager'")['name']
        self.assertEqual(log['user_name'], manager_name)
        # An edit through the approval form is logged too, an unchanged date is not.
        self.assertEqual(self.manager.put('/api/approvals/8', json={'official_deadline': '2026-12-31'}).status_code, 200)
        self.assertEqual(self.logs(8, 'DATES_CHANGED'), 1)
        self.assertEqual(self.manager.put('/api/approvals/8', json={'official_deadline': '2027-01-15'}).status_code, 200)
        self.assertEqual(self.logs(8, 'DATES_CHANGED'), 2)

    def test_14_closing_an_approval_cancels_a_pending_expedite_request(self):
        res = self.exec.post('/api/approvals/8/expedite', json={'reason': 'Authority hearing this week'})
        self.assertEqual(res.status_code, 201)
        req_id = res.json['id']
        self.set(8, internal_review_status='Review Approved', reference_number='AUTH/8')
        self.assertEqual(self.move(self.manager, 8, 'Approved', remarks='Granted').status_code, 200)
        req = self.one("SELECT * FROM expedite_requests WHERE id = ?", (req_id,))
        self.assertEqual(req['status'], 'Cancelled')
        self.assertEqual(self.manager.patch(f'/api/expedite-requests/{req_id}', json={'action': 'approve'}).status_code, 409)


# ============================================================================
# Internal review sign-off
# ============================================================================
class TestInternalReview(WorkflowCase):
    def review(self, client, approval_id, status, comments=''):
        return client.post(f'/api/approvals/{approval_id}/internal-review',
                           json={'internal_review_status': status, 'internal_review_comments': comments})

    def test_01_status_and_comments_are_validated(self):
        self.assertEqual(self.review(self.manager, 6, 'Whatever').status_code, 400)
        self.assertEqual(self.review(self.manager, 6, 'None').status_code, 400)
        res = self.review(self.manager, 6, 'Changes Requested', '  ')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json['field'], 'internal_review_comments')
        self.assertEqual(self.count("SELECT COUNT(*) FROM approval_reviews"), 0)

    def test_02_every_decision_is_kept_as_history(self):
        self.assertEqual(self.review(self.manager, 4, 'Pending Review', 'Looking at it').status_code, 200)
        self.assertEqual(self.review(self.admin, 4, 'Changes Requested', 'Fix the setback figure').status_code, 200)
        self.assertEqual(self.review(self.manager, 4, 'Review Approved', 'Figures corrected').status_code, 200)
        detail = self.exec.get('/api/approvals/4').json
        self.assertEqual([r['review_status'] for r in detail['reviews']],
                         ['Review Approved', 'Changes Requested', 'Pending Review'])
        self.assertEqual(detail['reviews'][1]['reviewer_role'], 'Legal Manager')
        self.assertEqual(detail['internal_review_status'], 'Review Approved')
        self.assertTrue(detail['internal_review_at'])
        self.assertEqual(self.logs(4, 'INTERNAL_REVIEW'), 3)

    def test_03_changes_requested_sends_a_ready_approval_back_to_documents_pending(self):
        logged = self.logs(6, 'STATUS_CHANGE')
        res = self.review(self.manager, 6, 'Changes Requested', 'Attach the structural certificate')
        self.assertEqual(res.status_code, 200)
        self.assertIn('Documents Pending', res.json['message'])
        self.assertEqual(self.row(6)['current_status'], 'Documents Pending')
        self.assertEqual(self.logs(6, 'STATUS_CHANGE'), logged + 1)
        # An approval that is not Ready for Submission keeps its status.
        self.assertEqual(self.review(self.manager, 4, 'Changes Requested', 'Fix it').status_code, 200)
        self.assertEqual(self.row(4)['current_status'], 'Under Review')

    def test_04_closed_approvals_cannot_be_signed_off_again(self):
        for aid in (OTHER_USER_APPROVAL, 16, 18):
            before = self.snapshot()
            self.assertEqual(self.review(self.manager, aid, 'Review Approved').status_code, 409, aid)
            self.assertEqual(self.snapshot(), before)

    def test_05_sign_off_notifies_the_people_connected_to_the_approval(self):
        self.review(self.manager, 4, 'Review Approved', 'Good to go')
        mine = self.notifications(4, EXEC_ID, 'REVIEW SIGNED OFF%')
        self.assertEqual(len(mine), 1)
        self.review(self.manager, 4, 'Changes Requested', 'Wrong survey number')
        self.assertEqual(len(self.notifications(4, EXEC_ID, 'CHANGES REQUESTED%')), 1)
        # The legal managers who supervise the approval hear about it as well.
        signed_off_for = {n['recipient_user_id'] for n in self.notifications(4, None, 'REVIEW SIGNED OFF%')}
        self.assertIn(self.user_id('legal_manager'), signed_off_for)

    def test_06_only_legal_managers_sign_off(self):
        self.assertEqual(self.review(self.exec, 4, 'Review Approved').status_code, 403)
        self.assertEqual(self.review(self.anonymous(), 4, 'Review Approved').status_code, 401)
        self.assertEqual(self.count("SELECT COUNT(*) FROM approval_reviews"), 0)

    def test_07_full_flow_draft_to_approved(self):
        """The whole journey with every gate: documents, sign-off, authority reference."""
        res = self.exec.post('/api/approvals', json={
            'project_id': 1, 'authority_id': 1, 'approval_type': 'Journey NOC', 'priority': 'Low'})
        self.assertEqual(res.status_code, 201)
        aid = res.json['id']
        self.assertEqual(self.move(self.exec, aid, 'Ready for Submission').status_code, 409)     # no documents
        self.assertEqual(self.upload(self.exec, aid).status_code, 201)
        self.assertEqual(self.move(self.exec, aid, 'Ready for Submission').status_code, 200)
        self.assertEqual(self.move(self.exec, aid, 'Submitted').status_code, 409)                  # not signed off
        self.assertEqual(self.review(self.manager, aid, 'Review Approved', 'Complete').status_code, 200)
        self.assertEqual(self.move(self.exec, aid, 'Submitted').status_code, 200)
        self.assertEqual(self.move(self.exec, aid, 'Under Review').status_code, 200)
        self.assertEqual(self.move(self.exec, aid, 'Clarification Required').status_code, 400)
        self.assertEqual(self.move(self.exec, aid, 'Clarification Required', remarks='Query 1').status_code, 200)
        self.assertEqual(self.move(self.exec, aid, 'Approved', remarks='ok').status_code, 400)      # no reference yet
        self.assertEqual(self.move(self.exec, aid, 'Approved', reference_number='AUTH-1', remarks='ok').status_code, 200)
        self.assertEqual(self.row(aid)['current_status'], 'Approved')
        self.assertEqual(self.review(self.manager, aid, 'Changes Requested', 'late').status_code, 409)


# ============================================================================
# Priority escalation and automatic expiry
# ============================================================================
class TestPriorityEscalation(WorkflowCase):
    def row_dict(self, **kw):
        base = {'current_status': 'Under Review', 'official_deadline': None, 'validity_expiry_date': None,
                'renewal_required': 0, 'renewal_due_date': None}
        base.update(kw)
        return base

    def test_01_the_floor_follows_the_documented_thresholds(self):
        cases = [(31, None), (30, 'Medium'), (16, 'Medium'), (15, 'High'), (8, 'High'),
                 (7, 'Critical'), (1, 'Critical'), (0, 'Critical'), (-1, 'Critical'), (-90, 'Critical')]
        for days, expected in cases:
            with self.subTest(days=days):
                floor, reason = workflow.priority_floor(self.row_dict(official_deadline=iso(days)), TODAY)
                self.assertEqual(floor, expected)
                self.assertEqual(bool(reason), expected is not None)
        self.assertEqual(workflow.priority_floor(self.row_dict(), TODAY), (None, None))
        self.assertEqual(workflow.priority_floor(self.row_dict(official_deadline='garbage'), TODAY), (None, None))

    def test_02_closed_approvals_and_untracked_certificates_are_not_escalated(self):
        past = iso(-10)
        for status in ('Rejected', 'Expired'):
            row = self.row_dict(current_status=status, official_deadline=past, validity_expiry_date=past,
                                renewal_required=1, renewal_due_date=past)
            self.assertEqual(workflow.priority_floor(row, TODAY), (None, None), status)
        approved_untracked = self.row_dict(current_status='Approved', official_deadline=past, validity_expiry_date=iso(3))
        self.assertEqual(workflow.priority_floor(approved_untracked, TODAY), (None, None))

    def test_03_approved_certificates_use_the_earlier_of_renewal_due_and_expiry(self):
        row = self.row_dict(current_status='Approved', renewal_required=1, renewal_due_date=iso(12), validity_expiry_date=iso(100))
        floor, reason = workflow.priority_floor(row, TODAY)
        self.assertEqual(floor, 'High')
        self.assertIn('Renewal due date', reason)
        row['renewal_due_date'] = iso(200)
        row['validity_expiry_date'] = iso(5)
        floor, reason = workflow.priority_floor(row, TODAY)
        self.assertEqual(floor, 'Critical')
        self.assertIn('Validity expiry', reason)
        # Once the renewal is filed the renewal due date has been met; the expiry still counts.
        row.update(renewal_due_date=iso(3), validity_expiry_date=iso(25))
        self.assertEqual(workflow.priority_floor(row, TODAY, renewal_filed=True)[0], 'Medium')
        self.assertEqual(workflow.priority_floor(row, TODAY, renewal_filed=False)[0], 'Critical')

    def test_04_maintenance_sets_every_priority_from_the_dates_and_logs_escalations(self):
        self.execute("UPDATE approvals SET priority_manual = 1, base_priority = 'Low' WHERE id = 14")
        result = self.maintain()
        self.assertGreaterEqual(result['escalated'], 1)
        self.assertEqual(result['expired'], 0)
        row = self.row(13)
        self.assertEqual(row['priority'], 'Critical')
        self.assertIn('Official deadline in 4 days', row['priority_reason'])
        self.assertTrue(row['priority_escalated_at'])
        log = self.one("SELECT * FROM activity_logs WHERE approval_id = 13 AND action_type = 'PRIORITY_ESCALATED'")
        self.assertEqual((log['user_name'], log['user_role'], log['old_value'], log['new_value']),
                         ('System', 'Automated', 'High', 'Critical'))
        notes = self.notifications(13, None, 'PRIORITY RAISED%')
        self.assertTrue(notes)
        self.assertEqual({n['reminder_type'] for n in notes}, {'PRIORITY'})
        self.assertIn(4, {n['recipient_user_id'] for n in notes})        # the assignee
        # Every automatic approval now carries exactly what its dates call for; a manual one keeps its choice.
        conn = get_db_connection()
        try:
            filed = workflow.renewal_filed_ids(conn)
        finally:
            conn.close()
        for r in self.rows("SELECT * FROM approvals"):
            if r['expedited']:
                expected = 'Critical'
            elif r['priority_manual']:
                expected = r['base_priority']
            else:
                expected = workflow.date_priority(r, TODAY, r['id'] in filed)[0]
            self.assertEqual(r['priority'], expected, f"approval {r['id']}")
        self.assertEqual(self.row(14)['priority'], 'Low')                 # manual Low despite a deadline in 27 days

    def test_05_maintenance_is_idempotent(self):
        self.maintain()
        snap = self.snapshot()
        again = self.maintain()
        self.assertEqual((again['expired'], again['priority_changed']), (0, 0))
        self.assertEqual(self.snapshot(), snap)
        # Without force the second run for the same date is skipped altogether.
        conn = get_db_connection()
        try:
            self.assertIsNone(workflow.run_maintenance(conn, TODAY))
        finally:
            conn.close()

    def test_06_extending_the_deadline_lowers_an_automatic_escalation_again(self):
        self.maintain()
        self.assertEqual(self.row(13)['priority'], 'Critical')
        self.assertEqual(self.manager.put('/api/approvals/13', json={'official_deadline': '2027-03-01'}).status_code, 200)
        row = self.row(13)
        self.assertEqual(row['priority'], 'Low')                       # no deadline within 30 days any more
        self.assertIsNone(row['priority_reason'])
        self.assertIsNone(row['priority_escalated_at'])
        log = self.one("SELECT * FROM activity_logs WHERE approval_id = 13 AND action_type = 'PRIORITY_REDUCED'")
        self.assertEqual((log['user_name'], log['old_value'], log['new_value']), ('System', 'Critical', 'Low'))

    def test_07_a_new_deadline_escalates_immediately_without_waiting_for_the_scheduler(self):
        res = self.manager.post('/api/deadlines/verify', json={
            'approval_id': 4, 'statutory_act_reference': 'Sec 12 Act', 'verified_deadline_date': iso(12)})
        self.assertEqual(res.status_code, 200)
        row = self.row(4)
        self.assertEqual((row['priority'], row['base_priority']), ('High', 'Medium'))
        self.assertIn('Official deadline in 12 days', row['priority_reason'])
        self.assertEqual(self.logs(4, 'PRIORITY_ESCALATED'), 1)

    def test_08_a_manual_priority_overrides_the_dates_until_handed_back(self):
        # Approval 14: deadline in 27 days, so the dates call for Medium.
        self.maintain()
        self.assertEqual(self.row(14)['priority'], 'Medium')
        res = self.exec.patch('/api/approvals/14/priority', json={'priority': 'Low', 'reason': 'Quiet authority'})
        self.assertEqual(res.status_code, 200)
        self.assertEqual((res.json['priority'], res.json['base_priority'], res.json['priority_manual']),
                         ('Low', 'Low', True))                          # lower than the dates: the person's choice wins
        self.assertEqual(self.logs(14, 'PRIORITY_CHANGED'), 1)
        self.assertEqual(self.maintain()['priority_changed'], 0)        # the daily run leaves a manual choice alone
        self.assertEqual(self.row(14)['priority'], 'Low')
        res = self.exec.patch('/api/approvals/14/priority', json={'priority': 'High', 'reason': 'Needs attention'})
        self.assertEqual((res.status_code, res.json['priority']), (200, 'High'))
        self.assertIsNone(self.row(14)['priority_reason'])
        # The detail shows what the dates alone would say.
        detail = self.exec.get('/api/approvals/14').json
        self.assertEqual((detail['priority_manual'], detail['priority_suggested']), (1, 'Medium'))
        # Handing it back to the dates.
        res = self.exec.patch('/api/approvals/14/priority', json={'priority': 'Auto', 'reason': 'Follow the deadline'})
        self.assertEqual((res.status_code, res.json['priority'], res.json['priority_manual']), (200, 'Medium', False))
        self.assertIn('Official deadline', self.row(14)['priority_reason'])
        self.assertEqual(self.exec.patch('/api/approvals/14/priority',
                                         json={'priority': 'Auto', 'reason': 'again'}).status_code, 409)

    def test_09_manual_priority_validation_and_permissions(self):
        patch = lambda client, aid, **body: client.patch(f'/api/approvals/{aid}/priority', json=body)
        self.assertEqual(patch(self.exec, 14, priority='Urgent', reason='abc').status_code, 400)
        self.assertEqual(patch(self.exec, 14, priority='High').status_code, 400)
        self.assertEqual(patch(self.exec, 14, priority='High', reason=' ').status_code, 400)
        self.assertEqual(patch(self.exec, OTHER_USER_APPROVAL, priority='High', reason='abc').status_code, 403)
        self.assertEqual(patch(self.anonymous(), 14, priority='High', reason='abc').status_code, 401)
        self.assertEqual(patch(self.manager, OTHER_USER_APPROVAL, priority='Low', reason='abc').status_code, 409)   # closed
        self.assertEqual(patch(self.manager, 14, priority='Auto', reason='abc').status_code, 409)                   # already automatic
        self.assertEqual(patch(self.manager, 9999, priority='Low', reason='abc').status_code, 404)
        self.assertEqual(self.row(14)['priority_manual'], 0)
        self.assertEqual(patch(self.manager, 14, priority='Low', reason='abc').status_code, 200)
        self.assertEqual(patch(self.manager, 14, priority='Low', reason='abc').status_code, 409)                    # unchanged

    def test_10_new_approvals_start_from_their_dates_unless_a_level_is_chosen(self):
        new = lambda **kw: self.manager.post('/api/approvals', json={
            'project_id': 1, 'authority_id': 1, 'approval_type': 'Prio', **kw})
        auto = new(official_deadline=iso(5))
        self.assertEqual(auto.status_code, 201, auto.get_data(as_text=True))
        row = self.row(auto.json['id'])
        self.assertEqual((row['priority'], row['priority_manual']), ('Critical', 0))   # deadline in 5 days
        self.assertIn('Official deadline in 5 days', row['priority_reason'])
        far = self.row(new(official_deadline=iso(90), priority='Auto').json['id'])
        self.assertEqual((far['priority'], far['priority_manual']), ('Low', 0))
        chosen = self.row(new(official_deadline=iso(5), priority='High').json['id'])
        self.assertEqual((chosen['priority'], chosen['priority_manual']), ('High', 1))  # a chosen level is kept
        self.assertEqual(new(priority='Extreme').status_code, 400)
        put = self.manager.put(f"/api/approvals/{auto.json['id']}", json={'priority': 'Low'})
        self.assertEqual(put.status_code, 200)
        self.assertEqual(self.row(auto.json['id'])['priority'], 'Low')          # a person's choice wins
        self.manager.put(f"/api/approvals/{auto.json['id']}", json={'priority': 'Auto'})
        self.assertEqual(self.row(auto.json['id'])['priority'], 'Critical')     # back to the dates
        self.assertEqual(self.manager.put('/api/approvals/4', json={'priority': 'Nope'}).status_code, 400)
        self.assertEqual(self.manager.put(f'/api/approvals/{OTHER_USER_APPROVAL}', json={'priority': 'Low'}).status_code, 409)

    def test_11_approved_certificates_are_escalated_for_renewal_and_expire_on_time(self):
        self.set(7, renewal_due_date=iso(6))                          # approval 7 is Approved and tracks renewal
        self.maintain()
        row = self.row(7)
        self.assertEqual(row['priority'], 'Critical')
        self.assertIn('Renewal due date', row['priority_reason'])
        # Expiry: yesterday expires, today does not, nothing set does not.
        self.set(2, validity_expiry_date=iso(-1), renewal_due_date=None)
        self.set(3, validity_expiry_date=iso(0), renewal_due_date=None)
        self.set(11, validity_expiry_date=None, renewal_required=0)
        result = self.maintain()
        self.assertEqual(result['expired'], 1)
        self.assertEqual(self.row(2)['current_status'], 'Expired')
        self.assertEqual(self.row(3)['current_status'], 'Approved')
        self.assertEqual(self.row(11)['current_status'], 'Approved')
        log = self.one("SELECT * FROM activity_logs WHERE approval_id = 2 AND action_type = 'STATUS_CHANGE'")
        self.assertEqual((log['user_name'], log['user_role'], log['old_value'], log['new_value']),
                         ('System', 'Automated', 'Approved', 'Expired'))
        self.assertIn('Expired', self.row(2)['remarks'])
        self.assertEqual(self.maintain()['expired'], 0)                 # nothing left to expire

    def test_12_the_run_check_action_runs_the_maintenance_for_managers_only(self):
        self.assertEqual(self.exec.post('/api/notifications/run-check').status_code, 403)
        self.set(2, validity_expiry_date=iso(-3), renewal_due_date=None)
        res = self.manager.post('/api/notifications/run-check')
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertEqual(res.json['expired'], 1)
        self.assertGreaterEqual(res.json['priority_changed'], 1)       # approval 13 among them
        self.assertEqual(self.row(13)['priority'], 'Critical')
        again = self.manager.post('/api/notifications/run-check').json
        self.assertEqual((again['expired'], again['priority_changed']), (0, 0))

    def test_13_reading_never_changes_data(self):
        self.set(2, validity_expiry_date=iso(-3), renewal_due_date=None)     # something maintenance WOULD change
        before = self.snapshot()
        for client in (self.exec, self.manager, self.admin):
            for url in ('/api/approvals', '/api/approvals/13', '/api/approvals/4/workflow', '/api/approvals/4/expedite',
                        '/api/approvals/7/renewals', '/api/expedite-requests', '/api/renewals', '/api/deadlines',
                        '/api/stats', '/api/notifications', '/api/projects'):
                self.assertEqual(client.get(url).status_code, 200, url)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.row(2)['current_status'], 'Approved')

    def test_14_the_command_line_check_runs_the_maintenance_on_the_chosen_database(self):
        from notifications import run_check_on_database
        self.set(2, validity_expiry_date=iso(-2), renewal_due_date=None)
        run_check_on_database('test', today=TODAY)
        self.assertEqual(self.row(2)['current_status'], 'Expired')
        self.assertEqual(self.row(13)['priority'], 'Critical')
        # A dry run changes nothing.
        self.set(3, validity_expiry_date=iso(-2), renewal_due_date=None)
        snap = self.snapshot()
        run_check_on_database('test', today=TODAY, dry_run=True)
        self.assertEqual(self.snapshot(), snap)


# ============================================================================
# Expedite requests
# ============================================================================
class TestExpedite(WorkflowCase):
    def ask(self, client, aid=EXEC_APPROVAL, reason='Authority hearing is next week', **extra):
        return client.post(f'/api/approvals/{aid}/expedite', json={'reason': reason, **extra})

    def decide(self, client, request_id, action, remarks=''):
        return client.patch(f'/api/expedite-requests/{request_id}', json={'action': action, 'remarks': remarks})

    def test_01_an_executive_request_waits_for_a_decision(self):
        res = self.ask(self.exec, requested_date=iso(10))
        self.assertEqual((res.status_code, res.json['status']), (201, 'Pending'))
        row = self.row(EXEC_APPROVAL)
        self.assertEqual((row['priority'], row['expedited']), ('Medium', 0))            # nothing changed yet
        req = self.one("SELECT * FROM expedite_requests WHERE id = ?", (res.json['id'],))
        self.assertEqual((req['status'], req['requested_by_id'], req['requested_by_role'], req['requested_date']),
                         ('Pending', EXEC_ID, 'Legal Executive', iso(10)))
        self.assertEqual(self.logs(EXEC_APPROVAL, 'EXPEDITE_REQUESTED'), 1)
        manager_note = self.notifications(EXEC_APPROVAL, self.user_id('legal_manager'), 'EXPEDITE REQUESTED%')
        self.assertEqual(len(manager_note), 1)
        state = self.exec.get(f'/api/approvals/{EXEC_APPROVAL}/expedite').json
        self.assertFalse(state['can_request'])
        self.assertEqual(state['pending']['id'], res.json['id'])
        self.assertFalse(state['can_decide'])
        self.assertTrue(self.manager.get(f'/api/approvals/{EXEC_APPROVAL}/expedite').json['can_decide'])

    def test_02_only_one_pending_request_per_approval(self):
        self.assertEqual(self.ask(self.exec).status_code, 201)
        self.assertEqual(self.ask(self.exec).status_code, 409)
        self.assertEqual(self.ask(self.manager).status_code, 409)
        self.assertEqual(self.count("SELECT COUNT(*) FROM expedite_requests"), 1)
        conn = _db()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO expedite_requests (approval_id, requested_by_id, requested_by_name, requested_by_role, "
                         "reason, status) VALUES (?, 3, 'x', 'y', 'duplicate', 'Pending')", (EXEC_APPROVAL,))
        conn.close()

    def test_03_request_validation(self):
        self.assertEqual(self.ask(self.exec, reason='').status_code, 400)
        self.assertEqual(self.ask(self.exec, reason='  no ').status_code, 400)
        self.assertEqual(self.ask(self.exec, reason='x' * 1001).status_code, 400)
        self.assertEqual(self.ask(self.exec, requested_date=iso(-1)).status_code, 400)
        self.assertEqual(self.ask(self.exec, requested_date='31/12/2026').status_code, 400)
        self.assertEqual(self.ask(self.exec, aid=OTHER_USER_APPROVAL).status_code, 403)
        self.assertEqual(self.ask(self.manager, aid=OTHER_USER_APPROVAL).status_code, 409)   # closed approval
        self.assertEqual(self.ask(self.exec, aid=16).status_code, 409)
        self.assertEqual(self.ask(self.manager, aid=9999).status_code, 404)
        self.assertEqual(self.count("SELECT COUNT(*) FROM expedite_requests"), 0)
        self.assertEqual(self.ask(self.exec, requested_date=iso(0)).status_code, 201)     # today is not the past

    def test_04_roles(self):
        self.assertEqual(self.ask(self.anonymous()).status_code, 401)
        res = self.ask(self.exec)
        rid = res.json['id']
        self.assertEqual(self.decide(self.exec, rid, 'approve').status_code, 403)
        self.assertEqual(self.decide(self.exec, rid, 'reject', 'no').status_code, 403)
        self.assertEqual(self.decide(self.anonymous(), rid, 'approve').status_code, 401)
        self.assertEqual(self.decide(self.manager, rid, 'explode').status_code, 400)
        self.assertEqual(self.decide(self.manager, 9999, 'approve').status_code, 404)
        self.assertEqual(self.one("SELECT status FROM expedite_requests WHERE id = ?", (rid,))['status'], 'Pending')
        # Everybody signed in can read.
        for client in (self.exec, self.manager):
            self.assertEqual(client.get('/api/expedite-requests?status=Pending').status_code, 200)
        listing = self.exec.get('/api/expedite-requests?status=Pending').json
        self.assertEqual([r['id'] for r in listing], [rid])
        self.assertEqual(listing[0]['approval_code'], 'LGL-2026-004')

    def test_05_approving_makes_the_case_critical_and_tells_the_requester(self):
        rid = self.ask(self.exec).json['id']
        res = self.decide(self.manager, rid, 'approve', 'Agreed, escalate it')
        self.assertEqual(res.status_code, 200)
        row = self.row(EXEC_APPROVAL)
        self.assertEqual((row['priority'], row['base_priority'], row['expedited']), ('Critical', 'Critical', 1))
        self.assertTrue(row['expedited_at'])
        req = self.one("SELECT * FROM expedite_requests WHERE id = ?", (rid,))
        self.assertEqual((req['status'], req['previous_priority'], req['resulting_priority'], req['decided_by_role']),
                         ('Approved', 'Medium', 'Critical', 'Legal Manager'))
        self.assertEqual(self.logs(EXEC_APPROVAL, 'EXPEDITE_APPROVED'), 1)
        self.assertEqual(len(self.notifications(EXEC_APPROVAL, EXEC_ID, 'CASE EXPEDITED%')), 1)
        self.assertEqual(self.decide(self.manager, rid, 'approve').status_code, 409)       # already decided
        self.assertEqual(self.decide(self.manager, rid, 'cancel').status_code, 409)
        state = self.exec.get(f'/api/approvals/{EXEC_APPROVAL}/expedite').json
        self.assertTrue(state['expedited'])
        self.assertFalse(state['can_request'])
        self.assertEqual(self.ask(self.exec).status_code, 409)                              # already expedited

    def test_06_an_expedited_case_stays_critical(self):
        self.assertEqual(self.ask(self.manager).status_code, 201)
        patch = lambda aid, **b: self.manager.patch(f'/api/approvals/{aid}/priority', json=b)
        self.assertEqual(patch(EXEC_APPROVAL, priority='Low', reason='try').status_code, 409)
        self.assertEqual(self.manager.put(f'/api/approvals/{EXEC_APPROVAL}', json={'priority': 'High'}).status_code, 409)
        # Moving the deadline far away does not take the escalation off.
        self.assertEqual(self.manager.put(f'/api/approvals/{EXEC_APPROVAL}', json={'official_deadline': '2028-01-01'}).status_code, 200)
        self.maintain()
        self.assertEqual(self.row(EXEC_APPROVAL)['priority'], 'Critical')

    def test_07_rejecting_needs_a_reason_and_leaves_the_approval_alone(self):
        rid = self.ask(self.exec).json['id']
        self.assertEqual(self.decide(self.manager, rid, 'reject').status_code, 400)
        self.assertEqual(self.decide(self.manager, rid, 'reject', 'Not justified by the date').status_code, 200)
        row = self.row(EXEC_APPROVAL)
        self.assertEqual((row['priority'], row['expedited']), ('Medium', 0))
        self.assertEqual(self.one("SELECT status FROM expedite_requests WHERE id = ?", (rid,))['status'], 'Rejected')
        self.assertEqual(self.logs(EXEC_APPROVAL, 'EXPEDITE_REJECTED'), 1)
        self.assertEqual(len(self.notifications(EXEC_APPROVAL, EXEC_ID, 'EXPEDITE DECLINED%')), 1)
        self.assertEqual(self.ask(self.exec, reason='New information: the hearing moved up').status_code, 201)   # may ask again

    def test_08_cancelling(self):
        rid = self.ask(self.exec).json['id']
        self.assertEqual(self.decide(self.exec, rid, 'cancel', 'Not needed').status_code, 200)
        self.assertEqual(self.one("SELECT status FROM expedite_requests WHERE id = ?", (rid,))['status'], 'Cancelled')
        self.assertEqual(self.decide(self.exec, rid, 'cancel').status_code, 409)
        rid2 = self.ask(self.exec).json['id']
        self.assertEqual(self.decide(self.manager, rid2, 'cancel').status_code, 200)
        self.assertEqual(self.row(EXEC_APPROVAL)['expedited'], 0)

    def test_09_an_admin_or_manager_request_takes_effect_at_once(self):
        res = self.ask(self.admin, reason='Board directive')
        self.assertEqual((res.status_code, res.json['status']), (201, 'Approved'))
        row = self.row(EXEC_APPROVAL)
        self.assertEqual((row['priority'], row['expedited']), ('Critical', 1))
        req = self.one("SELECT * FROM expedite_requests WHERE id = ?", (res.json['id'],))
        self.assertEqual((req['status'], req['decided_by_role']), ('Approved', 'Legal Manager'))

    def test_10_the_requester_is_the_signed_in_user_not_the_request_body(self):
        res = self.exec.post(f'/api/approvals/{EXEC_APPROVAL}/expedite', json={
            'reason': 'Needed quickly', 'requested_by_name': 'Mallory', 'requested_by_role': 'Legal Manager', 'status': 'Approved'})
        self.assertEqual(res.status_code, 201)
        req = self.one("SELECT * FROM expedite_requests WHERE id = ?", (res.json['id'],))
        self.assertEqual((req['requested_by_name'], req['requested_by_role'], req['status']),
                         (EXEC_NAME, 'Legal Executive', 'Pending'))


# ============================================================================
# Renewals
# ============================================================================
class TestRenewals(WorkflowCase):
    APPROVAL = 7          # Approved, tracks renewal, assigned to the executive

    def start(self, client=None, aid=APPROVAL, **extra):
        return (client or self.exec).post(f'/api/approvals/{aid}/renewals', json=extra)

    def step(self, rid, new_status=None, client=None, **fields):
        body = dict(fields)
        if new_status:
            body['new_status'] = new_status
        return (client or self.exec).patch(f'/api/renewals/{rid}/status', json=body)

    def renewal(self, rid):
        return self.one("SELECT * FROM renewals WHERE id = ?", (rid,))

    def file_renewal(self, rid, aid=APPROVAL):
        """Attach a renewal document and submit."""
        up = self.upload(self.exec, aid, name='renewal-form.pdf', renewal_id=rid)
        self.assertEqual(up.status_code, 201, up.get_data(as_text=True))
        res = self.step(rid, 'Submitted', authority_reference_number='REN/APP/55')
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))

    def test_01_eligibility_and_roles(self):
        info = self.exec.get(f'/api/approvals/{self.APPROVAL}/renewals').json
        self.assertTrue(info['can_start'])
        self.assertEqual(info['approval']['validity_expiry_date'], '2030-06-19')
        under_review = self.exec.get(f'/api/approvals/{EXEC_APPROVAL}/renewals').json
        self.assertFalse(under_review['can_start'])
        self.assertEqual(self.start(aid=EXEC_APPROVAL).status_code, 409)
        self.assertEqual(self.start(aid=16).status_code, 409)               # rejected
        self.assertEqual(self.start(self.exec, aid=OTHER_USER_APPROVAL).status_code, 403)
        self.assertEqual(self.start(self.anonymous()).status_code, 401)
        self.assertEqual(self.start(self.exec, aid=9999).status_code, 404)
        self.assertEqual(self.anonymous().get(f'/api/approvals/{self.APPROVAL}/renewals').status_code, 401)
        self.assertEqual(self.count("SELECT COUNT(*) FROM renewals"), 0)

    def test_02_starting_a_renewal(self):
        res = self.start(renewal_application_date=iso(-2), remarks='Applied on the portal')
        self.assertEqual(res.status_code, 201)
        rid = res.json['id']
        self.assertEqual(res.json['renewal_code'], f'REN-2026-{rid:03d}')
        row = self.renewal(rid)
        self.assertEqual((row['status'], row['cycle_number'], row['renewal_application_date'],
                          row['previous_validity_expiry_date'], row['previous_renewal_due_date'], row['initiated_by_name']),
                         ('Initiated', 1, iso(-2), '2030-06-19', '2030-03-19', EXEC_NAME))
        self.assertEqual(self.logs(self.APPROVAL, 'RENEWAL_INITIATED'), 1)
        self.assertEqual(self.start().status_code, 409)                      # one active renewal at a time
        self.assertEqual(self.start(self.manager).status_code, 409)
        self.assertEqual(self.start(renewal_application_date='soon', aid=21).status_code, 400)
        detail = self.exec.get(f'/api/approvals/{self.APPROVAL}').json
        self.assertEqual(len(detail['renewals']), 1)
        self.assertEqual(detail['renewals'][0]['allowed_next_statuses'], ['Submitted', 'Cancelled'])
        self.assertEqual(self.exec.get(f'/api/approvals/{self.APPROVAL}/renewals').json['active']['id'], rid)

    def test_03_starting_a_renewal_marks_the_approval_as_tracking_renewal(self):
        self.assertEqual(self.row(21)['renewal_required'], 0)
        self.assertEqual(self.start(aid=21).status_code, 201)
        self.assertEqual(self.row(21)['renewal_required'], 1)

    def test_04_renewal_stages_are_enforced(self):
        rid = self.start().json['id']
        self.assertEqual(self.step(rid, 'Approved', new_validity_expiry_date='2035-01-01').status_code, 409)
        self.assertEqual(self.step(rid, 'Under Review').status_code, 409)
        self.assertEqual(self.step(rid, 'Rejected', remarks='x').status_code, 409)
        self.assertEqual(self.step(rid, 'Bogus').status_code, 400)
        self.assertEqual(self.step(rid, 'Submitted').status_code, 400)                          # no authority reference
        no_doc = self.step(rid, 'Submitted', authority_reference_number='REN/1')
        self.assertEqual(no_doc.status_code, 409)
        self.assertIn('document', no_doc.json['error'].lower())
        self.assertEqual(self.renewal(rid)['status'], 'Initiated')
        self.assertEqual(self.step(rid, 'Cancelled').status_code, 400)                          # remarks needed
        self.assertEqual(self.step(9999, 'Submitted').status_code, 404)

    def test_05_renewal_documents_are_linked_to_the_renewal(self):
        rid = self.start().json['id']
        original = self.count("SELECT COUNT(*) FROM documents WHERE approval_id = ? AND renewal_id IS NULL", (self.APPROVAL,))
        res = self.upload(self.exec, self.APPROVAL, name='form-r.pdf', renewal_id=rid)
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        doc = self.one("SELECT * FROM documents WHERE id = ?", (res.json['id'],))
        self.assertEqual((doc['renewal_id'], doc['approval_id'], doc['category']), (rid, self.APPROVAL, 'Renewal Documents'))
        self.assertEqual(self.count("SELECT COUNT(*) FROM documents WHERE approval_id = ? AND renewal_id IS NULL", (self.APPROVAL,)), original)
        listed = self.exec.get(f'/api/approvals/{self.APPROVAL}/renewals').json['renewals'][0]['documents']
        self.assertEqual([d['id'] for d in listed], [res.json['id']])
        # Wrong renewal references are refused.
        project = self.row(self.APPROVAL)['project_id']
        bad = vs.post_document(self.exec, vs.make_pdf(), 'x.pdf', project_id=project, renewal_id=9999)
        self.assertEqual(bad.status_code, 404)
        mismatch = vs.post_document(self.exec, vs.make_pdf(), 'x.pdf', project_id=project, renewal_id=rid, approval_id=EXEC_APPROVAL)
        self.assertEqual(mismatch.status_code, 400)

    def test_06_approving_installs_the_new_dates_and_keeps_the_old_ones(self):
        before_docs = [tuple(r) for r in self.rows("SELECT id, approval_id, file_path FROM documents WHERE approval_id = ? ORDER BY id", (self.APPROVAL,))]
        rid = self.start().json['id']
        self.file_renewal(rid)
        self.assertEqual(self.renewal(rid)['submission_date'], TODAY.isoformat())
        self.assertEqual(self.step(rid, 'Under Review').status_code, 200)
        self.assertEqual(self.step(rid, 'Clarification Required').status_code, 400)               # remarks
        self.assertEqual(self.step(rid, 'Clarification Required', remarks='Need the fee challan').status_code, 200)
        self.assertEqual(self.step(rid, 'Under Review').status_code, 200)
        # The new expiry must be a real, later date.
        self.assertEqual(self.step(rid, 'Approved').status_code, 400)
        self.assertEqual(self.step(rid, 'Approved', new_validity_expiry_date='2030-06-19').status_code, 400)   # not later than current
        self.assertEqual(self.step(rid, 'Approved', new_validity_expiry_date='2029-01-01').status_code, 400)
        self.assertEqual(self.step(rid, 'Approved', new_validity_expiry_date='2035-06-19',
                                   new_renewal_due_date='2036-01-01').status_code, 400)           # due after expiry
        self.assertEqual(self.renewal(rid)['status'], 'Under Review')
        self.assertEqual(self.row(self.APPROVAL)['validity_expiry_date'], '2030-06-19')
        res = self.step(rid, 'Approved', new_validity_expiry_date='2035-06-19', remarks='Granted for 5 years')
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))

        approval = self.row(self.APPROVAL)
        self.assertEqual((approval['current_status'], approval['validity_expiry_date'], approval['renewal_due_date']),
                         ('Approved', '2035-06-19', '2035-03-21'))          # due date defaults to 90 days before expiry
        ren = self.renewal(rid)
        self.assertEqual((ren['status'], ren['previous_validity_expiry_date'], ren['previous_renewal_due_date'],
                          ren['new_validity_expiry_date'], ren['decision_date']),
                         ('Approved', '2030-06-19', '2030-03-19', '2035-06-19', TODAY.isoformat()))
        self.assertTrue(ren['completed_at'])
        reg = self.one("SELECT * FROM verified_deadlines WHERE approval_id = ? AND date_type = 'validity_expiry_date'", (self.APPROVAL,))
        self.assertEqual((reg['verified_deadline_date'], reg['previous_date']), ('2035-06-19', '2030-06-19'))
        self.assertEqual(self.logs(self.APPROVAL, 'RENEWAL_APPROVED'), 1)
        # The original documents are untouched.
        after_docs = [tuple(r) for r in self.rows("SELECT id, approval_id, file_path FROM documents WHERE approval_id = ? AND renewal_id IS NULL ORDER BY id", (self.APPROVAL,))]
        self.assertEqual(after_docs, before_docs)
        # A finished renewal cannot be changed; a new cycle can be started.
        self.assertEqual(self.step(rid, 'Rejected', remarks='no').status_code, 409)
        second = self.start()
        self.assertEqual(second.status_code, 201)
        self.assertEqual(self.renewal(second.json['id'])['cycle_number'], 2)
        self.assertEqual(self.renewal(second.json['id'])['previous_validity_expiry_date'], '2035-06-19')
        self.assertEqual(len(self.exec.get(f'/api/approvals/{self.APPROVAL}').json['renewals']), 2)

    def test_07_an_expired_certificate_returns_to_approved_when_the_renewal_is_approved(self):
        self.assertEqual(self.row(18)['current_status'], 'Expired')
        rid = self.start(aid=18).json['id']
        self.file_renewal(rid, aid=18)
        self.assertEqual(self.step(rid, 'Approved', new_validity_expiry_date='2031-10-14').status_code, 200)
        row = self.row(18)
        self.assertEqual((row['current_status'], row['validity_expiry_date']), ('Approved', '2031-10-14'))
        change = self.one("SELECT * FROM activity_logs WHERE approval_id = 18 AND action_type = 'STATUS_CHANGE' ORDER BY id DESC")
        self.assertEqual((change['old_value'], change['new_value']), ('Expired', 'Approved'))
        self.maintain()                                                   # and it stays approved
        self.assertEqual(self.row(18)['current_status'], 'Approved')

    def test_08_rejected_and_cancelled_renewals_leave_the_dates_alone(self):
        for outcome in ('Rejected', 'Cancelled'):
            rid = self.start().json['id']
            if outcome == 'Rejected':
                self.file_renewal(rid)
            self.assertEqual(self.step(rid, outcome).status_code, 400)
            self.assertEqual(self.step(rid, outcome, remarks='Because').status_code, 200)
            self.assertEqual(self.renewal(rid)['status'], outcome)
            approval = self.row(self.APPROVAL)
            self.assertEqual((approval['validity_expiry_date'], approval['renewal_due_date'], approval['current_status']),
                             ('2030-06-19', '2030-03-19', 'Approved'))
        self.assertEqual(self.count("SELECT COUNT(*) FROM renewals WHERE approval_id = ?", (self.APPROVAL,)), 2)

    def test_09_renewal_details_can_be_saved_without_moving_the_stage(self):
        rid = self.start().json['id']
        res = self.step(rid, fee_amount='1500.50', challan_number='CH-77')
        self.assertEqual(res.status_code, 200)
        ren = self.renewal(rid)
        self.assertEqual((ren['status'], ren['fee_amount'], ren['challan_number']), ('Initiated', 1500.5, 'CH-77'))
        self.assertEqual(self.step(rid, fee_amount='-3').status_code, 400)
        self.assertEqual(self.step(rid, submission_date='yesterday').status_code, 400)
        self.assertEqual(self.logs(self.APPROVAL, 'RENEWAL_UPDATED'), 1)

    def test_10_filing_the_renewal_stops_the_renewal_due_reminders(self):
        self.set(self.APPROVAL, renewal_due_date=iso(7), validity_expiry_date=iso(60))   # reminders go out at exact milestones
        def reminder_types():
            conn = get_db_connection()
            try:
                return {p['reminder_type'] for p in plan_notifications(conn, TODAY) if p['approval_id'] == self.APPROVAL}
            finally:
                conn.close()
        self.assertEqual(reminder_types(), {'RENEWAL_DUE'})
        rid = self.start().json['id']
        self.assertEqual(reminder_types(), {'RENEWAL_DUE'})               # only started, not filed
        self.file_renewal(rid)
        self.assertEqual(reminder_types(), set())
        self.set(self.APPROVAL, validity_expiry_date=iso(7))
        self.assertEqual(reminder_types(), {'VALIDITY_EXPIRY'})            # expiry reminders continue
        self.assertEqual(self.step(rid, 'Cancelled', remarks='Withdrawn').status_code, 409)   # a filed renewal cannot be cancelled

    def test_11_priority_follows_the_renewal(self):
        self.set(self.APPROVAL, renewal_due_date=iso(6))
        self.maintain()
        self.assertEqual(self.row(self.APPROVAL)['priority'], 'Critical')
        rid = self.start().json['id']
        self.file_renewal(rid)
        row = self.row(self.APPROVAL)
        self.assertEqual(row['priority'], 'Low')                           # filed: the due date no longer drives it
        self.assertIsNone(row['priority_reason'])

    def test_12_renewal_listing(self):
        rid = self.start().json['id']
        listing = self.exec.get('/api/renewals').json
        self.assertEqual([r['id'] for r in listing], [rid])
        self.assertEqual(listing[0]['approval_code'], 'LGL-2026-007')
        self.assertEqual(self.exec.get('/api/renewals?status=Approved').json, [])
        self.assertEqual(json.dumps(self.exec.get('/api/renewals?status=Initiated').json[0]['status']), '"Initiated"')

    def test_13_authority_lead_period_recommends_and_persists_due_date(self):
        # Days: validity − 60.
        res = self.exec.post('/api/approvals', json={
            'project_id': 1, 'authority_id': 1, 'approval_type': 'Lead Period NOC',
            'renewal_required': True, 'validity_expiry_date': '2031-06-19',
            'authority_lead_period': 60, 'authority_lead_unit': 'days',
        })
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        aid = res.json['id']
        row = self.row(aid)
        self.assertEqual((row['authority_lead_period'], row['authority_lead_unit'], row['renewal_due_date']),
                         (60, 'days', '2031-04-20'))
        detail = self.exec.get(f'/api/approvals/{aid}').json
        self.assertEqual(detail['recommended_renewal_due_date'], '2031-04-20')
        self.assertFalse(detail['preparation_should_begin'])

        # Explicit due date is kept (not overwritten by the lead calculation).
        res2 = self.exec.post('/api/approvals', json={
            'project_id': 1, 'authority_id': 1, 'approval_type': 'Lead Period Manual Due',
            'renewal_required': True, 'validity_expiry_date': '2031-06-19',
            'renewal_due_date': '2031-01-15',
            'authority_lead_period': 90, 'authority_lead_unit': 'days',
        })
        self.assertEqual(res2.status_code, 201)
        self.assertEqual(self.row(res2.json['id'])['renewal_due_date'], '2031-01-15')

        # Months: calendar subtraction (31 Jan − 1 month = 31 Dec prior year).
        res3 = self.exec.post('/api/approvals', json={
            'project_id': 1, 'authority_id': 1, 'approval_type': 'Lead Period Months',
            'renewal_required': True, 'validity_expiry_date': '2031-01-31',
            'authority_lead_period': 1, 'authority_lead_unit': 'months',
        })
        self.assertEqual(res3.status_code, 201)
        self.assertEqual(self.row(res3.json['id'])['renewal_due_date'], '2030-12-31')

        # Persist lead update on an existing Approved certificate; due stays editable.
        put = self.exec.put(f'/api/approvals/{self.APPROVAL}', json={
            'authority_lead_period': 30, 'authority_lead_unit': 'days',
            'renewal_due_date': '2030-02-01',
        })
        self.assertEqual(put.status_code, 200, put.get_data(as_text=True))
        updated = self.row(self.APPROVAL)
        self.assertEqual((updated['authority_lead_period'], updated['authority_lead_unit'],
                          updated['renewal_due_date']), (30, 'days', '2030-02-01'))
        renewals = self.exec.get(f'/api/approvals/{self.APPROVAL}/renewals').json
        self.assertEqual(renewals['approval']['authority_lead_period'], 30)
        self.assertEqual(renewals['approval']['recommended_renewal_due_date'], '2030-05-20')  # 2030-06-19 − 30d
        self.assertFalse(renewals['approval']['preparation_should_begin'])

        # Blank due on PUT recalculates from validity − lead.
        put2 = self.exec.put(f'/api/approvals/{self.APPROVAL}', json={
            'authority_lead_period': 45, 'authority_lead_unit': 'days',
            'renewal_due_date': '',
        })
        self.assertEqual(put2.status_code, 200)
        self.assertEqual(self.row(self.APPROVAL)['renewal_due_date'], '2030-05-05')

    def test_14_renewal_approve_uses_stored_lead_period_and_shows_preparation_warning(self):
        self.set(self.APPROVAL, authority_lead_period=45, authority_lead_unit='days',
                 renewal_due_date=iso(-1), validity_expiry_date=iso(60))
        payload = self.exec.get(f'/api/approvals/{self.APPROVAL}/renewals').json['approval']
        self.assertTrue(payload['preparation_should_begin'])
        self.assertEqual(payload['recommended_renewal_due_date'], iso(15))  # 60 − 45

        rid = self.start().json['id']
        self.file_renewal(rid)
        self.assertEqual(self.step(rid, 'Under Review').status_code, 200)
        # No explicit next due → 45 days before the new expiry (not the hard-coded 90).
        res = self.step(rid, 'Approved', new_validity_expiry_date='2035-06-19', remarks='Granted')
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertEqual(self.row(self.APPROVAL)['renewal_due_date'], '2035-05-05')

    def test_15_lead_period_helpers_and_validation(self):
        self.assertEqual(workflow.recommended_renewal_due_date('2030-06-19', 90, 'days'), '2030-03-21')
        self.assertEqual(workflow.recommended_renewal_due_date('2031-03-31', 1, 'months'), '2031-02-28')
        self.assertEqual(workflow.recommended_renewal_due_date('2031-03-31', None, 'days'), '2030-12-31')  # default 90
        bad = self.exec.post('/api/approvals', json={
            'project_id': 1, 'authority_id': 1, 'approval_type': 'Bad Lead',
            'renewal_required': True, 'validity_expiry_date': '2031-06-19',
            'authority_lead_period': 0, 'authority_lead_unit': 'days',
        })
        self.assertEqual(bad.status_code, 400)
        bad_unit = self.exec.put(f'/api/approvals/{self.APPROVAL}', json={
            'authority_lead_period': 10, 'authority_lead_unit': 'weeks',
        })
        self.assertEqual(bad_unit.status_code, 400)
        row = {
            'current_status': 'Approved', 'renewal_required': 1,
            'renewal_due_date': iso(0), 'validity_expiry_date': iso(90),
            'authority_lead_period': 90, 'authority_lead_unit': 'days',
        }
        self.assertTrue(workflow.preparation_should_begin(row, TODAY))
        row['renewal_due_date'] = iso(1)
        self.assertFalse(workflow.preparation_should_begin(row, TODAY))


# ============================================================================
# Regulatory date tracking
# ============================================================================
class TestRegulatoryDates(WorkflowCase):
    def setUp(self):
        super().setUp()
        self.seeded_entries = self.count("SELECT COUNT(*) FROM verified_deadlines")

    def entries(self):
        """Verified-date entries made during the test (the sample data already has a few)."""
        return self.count("SELECT COUNT(*) FROM verified_deadlines") - self.seeded_entries

    def verify(self, client=None, aid=EXEC_APPROVAL, date='2026-12-30', act='Sec 12 Telangana Act', **extra):
        return (client or self.manager).post('/api/deadlines/verify', json={
            'approval_id': aid, 'statutory_act_reference': act, 'verified_deadline_date': date, **extra})

    def test_01_the_default_entry_sets_the_official_deadline_and_remembers_the_old_one(self):
        manager = self.one("SELECT id, name FROM users WHERE username = 'legal_manager'")
        res = self.verify(regulatory_notes='Read from the gazette')
        self.assertEqual(res.status_code, 200)
        self.assertEqual((res.json['date_type'], res.json['previous_date']), ('official_deadline', '2026-12-20'))
        self.assertEqual(self.row(EXEC_APPROVAL)['official_deadline'], '2026-12-30')
        rec = self.one("SELECT * FROM verified_deadlines WHERE approval_id = ?", (EXEC_APPROVAL,))
        self.assertEqual((rec['date_type'], rec['previous_date'], rec['entered_by'], rec['entered_by_id'], rec['source_document_id']),
                         ('official_deadline', '2026-12-20', manager['name'], manager['id'], None))
        self.assertEqual(self.logs(EXEC_APPROVAL, 'DEADLINE_UPDATED'), 1)

    def test_02_validity_and_renewal_due_dates_can_be_verified(self):
        self.assertEqual(self.verify(date='2028-01-31', date_type='validity_expiry_date').status_code, 200)
        self.assertEqual(self.verify(date='2027-12-01', date_type='renewal_due_date').status_code, 200)
        row = self.row(EXEC_APPROVAL)
        self.assertEqual((row['validity_expiry_date'], row['renewal_due_date'], row['official_deadline']),
                         ('2028-01-31', '2027-12-01', '2026-12-20'))
        history = self.exec.get(f'/api/approvals/{EXEC_APPROVAL}').json['verified_deadlines']
        self.assertEqual({h['date_type'] for h in history}, {'validity_expiry_date', 'renewal_due_date'})
        by_type = {h['date_type']: h for h in history}
        self.assertEqual(by_type['validity_expiry_date']['previous_date'], '2027-12-10')
        self.assertIsNone(by_type['renewal_due_date']['previous_date'])

    def test_03_dates_must_agree_with_each_other(self):
        # Approval 4 expires on 2027-12-10.
        self.assertEqual(self.verify(date='2027-03-01', date_type='renewal_due_date').status_code, 200)
        self.assertEqual(self.verify(date='2027-12-11', date_type='renewal_due_date').status_code, 400)      # after the expiry
        self.assertEqual(self.verify(date='2027-02-01', date_type='validity_expiry_date').status_code, 400)  # before the due date
        self.assertEqual(self.row(EXEC_APPROVAL)['validity_expiry_date'], '2027-12-10')
        self.set(EXEC_APPROVAL, submission_date='2026-11-01')
        before = self.row(EXEC_APPROVAL)['official_deadline']
        self.assertEqual(self.verify(date='2026-10-31').status_code, 400)                                   # before submission
        self.assertEqual(self.row(EXEC_APPROVAL)['official_deadline'], before)

    def test_04_input_validation(self):
        self.assertEqual(self.verify(date_type='creation_date').status_code, 400)
        self.assertEqual(self.verify(date='31-12-2026').status_code, 400)
        self.assertEqual(self.verify(act='').status_code, 400)
        self.assertEqual(self.verify(date='').status_code, 400)
        self.assertEqual(self.verify(aid=9999).status_code, 404)
        self.assertEqual(self.verify(source_document_id='abc').status_code, 400)
        self.assertEqual(self.entries(), 0)

    def test_05_closed_approvals(self):
        self.assertEqual(self.verify(self.manager, aid=OTHER_USER_APPROVAL).status_code, 409)               # official deadline, Approved
        self.assertEqual(self.verify(self.manager, aid=OTHER_USER_APPROVAL, date='2034-01-31',
                                     date_type='validity_expiry_date').status_code, 200)                    # validity still meaningful
        self.assertEqual(self.verify(self.manager, aid=16, date_type='validity_expiry_date', date='2030-01-01').status_code, 409)
        self.assertEqual(self.verify(self.manager, aid=16).status_code, 409)

    def test_06_the_citation_can_name_a_source_document(self):
        doc = self.one("SELECT id FROM documents WHERE approval_id = ?", (EXEC_APPROVAL,))['id']
        res = self.verify(source_document_id=doc)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.one("SELECT source_document_id FROM verified_deadlines WHERE approval_id = ?",
                                  (EXEC_APPROVAL,))['source_document_id'], doc)
        foreign = self.one("SELECT id FROM documents WHERE approval_id = 1")['id']
        self.assertEqual(self.verify(source_document_id=foreign, date='2026-12-31').status_code, 400)
        self.assertEqual(self.entries(), 1)

    def test_07_roles(self):
        # Regulatory date verification is Legal Manager only (not Legal Executive).
        self.assertEqual(self.verify(self.exec).status_code, 403)
        self.assertEqual(self.verify(self.exec, aid=OTHER_USER_APPROVAL, date_type='validity_expiry_date', date='2034-01-01').status_code, 403)
        self.assertEqual(self.verify(self.anonymous()).status_code, 401)
        self.assertEqual(self.verify(self.admin).status_code, 200)
        self.assertEqual(self.entries(), 1)

    def test_08_a_date_stays_marked_verified_only_while_it_matches_the_citation(self):
        cited = iso(10)
        manager_name = self.one("SELECT name FROM users WHERE username = 'legal_manager'")['name']
        self.verify(date=cited)
        detail = self.exec.get(f'/api/approvals/{EXEC_APPROVAL}').json
        v = detail['date_verification']['official_deadline']
        self.assertTrue(v['verified'])
        self.assertEqual((v['statutory_act_reference'], v['verified_deadline_date'], v['entered_by']),
                         ('Sec 12 Telangana Act', cited, manager_name))
        # The deadlines board carries the same flag (the date is 10 days away, so it is listed as upcoming).
        board = self.exec.get('/api/deadlines').json
        item = next(d for d in board['upcoming_deadlines'] if d['id'] == EXEC_APPROVAL)
        self.assertIn('official_deadline', item['date_verification'])
        self.assertIsNone(item['active_renewal'])
        self.assertFalse(item['expedite_pending'])
        # Edited afterwards without a citation: no longer verified, and the edit is logged.
        self.assertEqual(self.exec.put(f'/api/approvals/{EXEC_APPROVAL}', json={'official_deadline': '2027-02-02'}).status_code, 200)
        self.assertNotIn('official_deadline', self.exec.get(f'/api/approvals/{EXEC_APPROVAL}').json['date_verification'])
        log = self.one("SELECT details FROM activity_logs WHERE approval_id = ? AND action_type = 'DATES_CHANGED'", (EXEC_APPROVAL,))
        self.assertIn(f'{cited} -> 2027-02-02', log['details'])
        self.assertEqual(self.entries(), 1)                                              # history kept
        # Citing it again makes it verified again.
        self.verify(date='2027-02-02', act='Notification 44/2026')
        self.assertEqual(self.exec.get(f'/api/approvals/{EXEC_APPROVAL}').json['date_verification']['official_deadline']['statutory_act_reference'],
                         'Notification 44/2026')

    def test_09_every_date_edit_is_recorded_with_the_user_and_old_and_new_value(self):
        self.assertEqual(self.exec.put(f'/api/approvals/{EXEC_APPROVAL}', json={
            'official_deadline': '2027-02-02', 'expected_approval_date': '2027-01-10'}).status_code, 200)
        log = self.one("SELECT * FROM activity_logs WHERE approval_id = ? AND action_type = 'DATES_CHANGED'", (EXEC_APPROVAL,))
        self.assertEqual(log['user_name'], EXEC_NAME)
        self.assertIn('Official statutory deadline: 2026-12-20 -> 2027-02-02', log['details'])
        self.assertIn('Expected approval date', log['details'])
        # Saving the same values again is not a change.
        self.exec.put(f'/api/approvals/{EXEC_APPROVAL}', json={'official_deadline': '2027-02-02', 'remarks': 'note'})
        self.assertEqual(self.logs(EXEC_APPROVAL, 'DATES_CHANGED'), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
