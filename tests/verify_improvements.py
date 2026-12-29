"""
Tests for the notification improvements, user and role management, the complete audit history and
the dashboard / report improvements.

Isolated exactly like verify_workflow.py / verify_auth.py / verify_system.py: importing them creates a
temporary directory and points CSCD_DATABASE_PATH / CSCD_UPLOAD_FOLDER into it before the application is
imported. Every test starts from a freshly seeded temporary database with throwaway account passwords
and "today" is pinned to 2026-11-18. The original database, the development database and the real
uploads folder are never opened.

Run:  python verify_improvements.py
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import csv
import io
import os
import re
import shutil
import sqlite3
import unittest
from unittest import mock

import verify_system as vs
from verify_auth import PASSWORDS, EXEC_ID, EXEC_NAME, _db
from verify_workflow import WorkflowCase, EXEC_APPROVAL, iso

import accounts
import audit
import auth
from app import app
from database import get_db_connection, init_db

NEW_PASSWORD = 'Brand-New-Pass-2026!'
ANOTHER_PASSWORD = 'Another-Fresh-Pass-77!'


class ImprovementCase(WorkflowCase):
    # -- small helpers ----------------------------------------------------------
    def signin(self, username, password):
        """(client, response) for a sign-in attempt; the client carries the CSRF token on success."""
        client = app.test_client()
        res = client.post('/api/auth/login', json={'username': username, 'password': password})
        if res.status_code == 200:
            client.environ_base['HTTP_X_CSRF_TOKEN'] = res.json['csrf_token']
        return client, res

    def audit_rows(self, where='1=1', params=()):
        return self.rows(f"SELECT * FROM audit_events WHERE {where} ORDER BY id", params)

    def audit_count(self, where='1=1', params=()):
        return self.count(f"SELECT COUNT(*) FROM audit_events WHERE {where}", params)

    def add_user(self, role='Legal Executive', username=None, email=None, name=None, password=None, client=None):
        n = self.count("SELECT COUNT(*) FROM users") + 1
        body = {'name': name or f'Test Person {n}', 'email': email or f'person{n}@example.test', 'role': role}
        if username:
            body['username'] = username
        if password:
            body['password'] = password
        res = (client or self.admin).post('/api/users', json=body)
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        return res.json

    def open_count(self, user_id):
        return self.count("SELECT COUNT(*) FROM approvals WHERE assigned_to_id = ? "
                          "AND current_status NOT IN ('Approved', 'Rejected')", (user_id,))


# ============================================================================
# AUDIT HISTORY
# ============================================================================
class TestAuditHistory(ImprovementCase):
    def test_01_every_activity_row_is_copied_and_new_ones_are_copied_by_the_trigger(self):
        activity = self.count("SELECT COUNT(*) FROM activity_logs")
        self.assertGreaterEqual(activity, 5)
        self.assertEqual(self.audit_count("source = 'activity'"), activity)
        before = self.audit_count()
        res = self.manager.patch(f'/api/approvals/{EXEC_APPROVAL}/assign', json={'assigned_to_id': EXEC_ID, 'remarks': 'same'})
        self.assertEqual(res.status_code, 200)
        added = self.rows("SELECT * FROM audit_events WHERE approval_id = ? ORDER BY id DESC LIMIT 1", (EXEC_APPROVAL,))[0]
        self.assertGreater(self.audit_count(), before)
        self.assertEqual(added['category'], 'APPROVAL')
        self.assertEqual(added['approval_code'], self.row(EXEC_APPROVAL)['approval_code'])
        self.assertEqual(added['actor_name'], 'Pooja Nambiar')
        self.assertEqual(added['actor_role'], 'Legal Manager')
        self.assertEqual(self.audit_count("source = 'activity'"), self.count("SELECT COUNT(*) FROM activity_logs"))

    def test_02_the_history_cannot_be_edited_or_deleted(self):
        conn = _db()
        try:
            for sql in ("UPDATE audit_events SET summary = 'tampered' WHERE id = 1",
                        "DELETE FROM audit_events WHERE id = 1",
                        "DELETE FROM audit_events"):
                with self.assertRaises(sqlite3.DatabaseError, msg=sql):
                    conn.execute(sql)
        finally:
            conn.close()
        self.assertNotEqual(self.one("SELECT summary FROM audit_events WHERE id = 1")['summary'], 'tampered')
        self.assertGreater(self.audit_count(), 0)
        # no route can change it either
        for method in ('put', 'patch', 'delete', 'post'):
            self.assertEqual(getattr(self.admin, method)('/api/audit', json={}).status_code, 405, method)
        self.assertEqual(self.admin.delete('/api/audit/1').status_code, 404)

    def test_03_backfill_runs_once_and_migration_is_idempotent(self):
        legacy = os.path.join(vs._TEMP_DIR, 'legacy_audit.db')
        shutil.copyfile(vs._TEMP_DB, legacy)
        conn = sqlite3.connect(legacy)
        try:
            # Make it look like a database from before the audit history existed.
            conn.execute("DROP TRIGGER trg_activity_to_audit")
            conn.execute("DROP TRIGGER trg_audit_no_delete")
            conn.execute("DELETE FROM audit_events")
            conn.execute("DELETE FROM system_state WHERE key = 'audit_backfilled'")
            conn.commit()
            activity = conn.execute("SELECT COUNT(*) FROM activity_logs").fetchone()[0]
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], 0)
        finally:
            conn.close()
        init_db(legacy)
        init_db(legacy)              # a second start must not copy anything again
        conn = sqlite3.connect(legacy)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], activity)
            self.assertEqual(conn.execute("SELECT COUNT(DISTINCT source_activity_id) FROM audit_events").fetchone()[0], activity)
            # the triggers exist again
            names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
            self.assertTrue({'trg_activity_to_audit', 'trg_audit_no_update', 'trg_audit_no_delete'} <= names)
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("DELETE FROM audit_events")
        finally:
            conn.close()

    def test_04_who_may_read_the_history(self):
        self.assertEqual(self.anonymous().get('/api/audit').status_code, 401)
        self.assertEqual(self.exec.get('/api/audit').status_code, 403)
        self.assertEqual(self.exec.get('/api/audit/export').status_code, 403)
        # Legal Managers see the complete history, including sign-in and user events.
        self.signin('legal_exec', 'wrong-password-here')
        self.add_user()
        for client in (self.admin, self.manager):
            view = client.get('/api/audit?page_size=200').json
            self.assertEqual({c['id'] for c in view['facets']['categories']},
                             {'AUTH', 'USER', 'APPROVAL', 'DOCUMENT', 'PROJECT', 'REPORT', 'SYSTEM'})
            self.assertTrue({e['category'] for e in view['events']} >= {'AUTH', 'USER', 'APPROVAL'})
        self.assertEqual(self.manager.get('/api/audit?category=AUTH').status_code, 200)
        self.assertEqual(self.manager.get('/api/audit?category=USER').status_code, 200)
        self.assertGreater(self.manager.get('/api/audit?action=LOGIN_FAILED').json['total'], 0)
        self.assertEqual(self.admin.get('/api/audit?category=NOPE').status_code, 400)

    def test_05_filters_search_and_paging(self):
        total = self.admin.get('/api/audit?page_size=200').json['total']
        self.assertEqual(total, self.audit_count())
        first = self.admin.get('/api/audit?page_size=5&page=1').json
        second = self.admin.get('/api/audit?page_size=5&page=2').json
        self.assertEqual(len(first['events']), 5)
        self.assertEqual(first['pages'], -(-total // 5))
        self.assertFalse({e['id'] for e in first['events']} & {e['id'] for e in second['events']})
        times = [(e['occurred_at'], e['id']) for e in first['events']]
        self.assertEqual(times, sorted(times, reverse=True))                       # newest first
        self.assertEqual(self.admin.get('/api/audit?page_size=5&page=9999').json['page'], first['pages'])
        self.manager.patch(f'/api/approvals/{EXEC_APPROVAL}/assign', json={'assigned_to_id': EXEC_ID})   # guarantees an event
        by_approval = self.admin.get(f'/api/audit?approval_id={EXEC_APPROVAL}&page_size=200').json
        self.assertGreater(by_approval['total'], 0)
        self.assertTrue(all(e['approval_id'] == EXEC_APPROVAL for e in by_approval['events']))
        code = self.row(EXEC_APPROVAL)['approval_code']
        total = self.audit_count()
        searched = self.admin.get(f'/api/audit?q={code}&page_size=200').json
        self.assertGreaterEqual(searched['total'], by_approval['total'])
        self.assertEqual(self.admin.get('/api/audit?q=zzzz-no-such-text').json['total'], 0)
        self.assertEqual(self.admin.get('/api/audit?q=%25').json['total'], 0)      # % is searched literally
        status = self.admin.get('/api/audit?action=RECORD_CREATED&page_size=200').json
        self.assertTrue(status['total'] > 0 and all(e['action_type'] == 'RECORD_CREATED' for e in status['events']))
        today_rows = self.audit_count("date(occurred_at) = date('now')")
        self.assertEqual(self.admin.get('/api/audit?from=2999-01-01').json['total'], 0)
        self.assertEqual(self.admin.get('/api/audit?to=1999-01-01').json['total'], 0)
        self.assertEqual(self.admin.get('/api/audit?from=1999-01-01&to=2999-01-01').json['total'], total)
        self.assertGreaterEqual(today_rows, 0)
        actor = self.admin.get('/api/audit?page_size=200').json['facets']['actors']
        self.assertTrue(actor)
        for bad in ('page=0', 'page=abc', 'page_size=0', 'page_size=201', 'from=18-11-2026', 'to=tomorrow',
                    'actor_id=x', 'approval_id=1.5'):
            self.assertEqual(self.admin.get(f'/api/audit?{bad}').status_code, 400, bad)

    def test_06_filter_by_actor(self):
        manager_id = self.user_id('legal_manager')
        self.signin('legal_manager', PASSWORDS['legal_manager'])
        res = self.admin.get(f'/api/audit?actor_id={manager_id}&page_size=200').json
        self.assertGreater(res['total'], 0)
        self.assertTrue(all(e['actor_user_id'] == manager_id for e in res['events']))

    def test_07_csv_export_is_filtered_formula_safe_and_audited(self):
        self.add_user(name='=HYPERLINK("http://bad.test","x")')
        before = self.audit_count("action_type = 'AUDIT_EXPORTED'")
        res = self.admin.get('/api/audit/export?category=USER')
        self.assertEqual(res.status_code, 200)
        self.assertIn('text/csv', res.headers['Content-Type'])
        self.assertIn('Audit_History_', res.headers['Content-Disposition'])
        rows = list(csv.reader(io.StringIO(res.get_data(as_text=True))))
        self.assertEqual(rows[0][:6], ['Event ID', 'Time', 'Actor', 'Role', 'Category', 'Action'])
        self.assertEqual(len(rows) - 1, self.audit_count("category = 'USER'"))
        self.assertTrue(all(r[4] == 'Users & roles' for r in rows[1:]))
        for row in rows[1:]:
            for cell in row:
                self.assertFalse(cell[:1] in ('=', '+', '@'), f'formula-like cell exported unchanged: {cell!r}')
        self.assertIn("'=HYPERLINK", res.get_data(as_text=True))
        self.assertEqual(self.audit_count("action_type = 'AUDIT_EXPORTED'"), before + 1)
        event = self.audit_rows("action_type = 'AUDIT_EXPORTED'")[-1]
        self.assertEqual((event['category'], event['actor_name']), ('REPORT', 'Vikramaditya Sharma'))

    def test_08_history_survives_deleting_an_approval_and_a_project(self):
        created = self.admin.post('/api/projects', json={
            'code': 'PRJ-AUDIT-1', 'name': 'Audit Trail Towers', 'location': 'Hitech City', 'project_manager': 'A. Person',
            'start_date': '2026-11-18', 'status': 'Statutory Clearance'})
        self.assertEqual(created.status_code, 201)
        pid = created.json['id']
        ap = self.manager.post('/api/approvals', json={'project_id': pid, 'authority_id': 1, 'approval_type': 'Audit NOC'})
        self.assertEqual(ap.status_code, 201)
        aid = ap.json['id']
        code = self.row(aid)['approval_code']
        self.assertEqual(self.exec.delete(f'/api/approvals/{aid}').status_code, 403)            # deleting is Legal Manager only
        self.assertEqual(self.audit_count("action_type = 'APPROVAL_DELETED'"), 0)
        self.assertEqual(self.manager.delete(f'/api/approvals/{aid}').status_code, 200)
        self.assertEqual(self.logs(aid), 0)                                            # activity rows went with the approval
        kept = self.audit_rows("approval_id = ?", (aid,))
        self.assertTrue(kept)
        self.assertTrue(all(r['approval_code'] == code for r in kept))
        deleted = [r for r in kept if r['action_type'] == 'APPROVAL_DELETED']
        self.assertEqual(len(deleted), 1)
        self.assertEqual((deleted[0]['category'], deleted[0]['actor_name']), ('APPROVAL', 'Pooja Nambiar'))
        self.assertEqual(self.admin.delete(f'/api/projects/{pid}').status_code, 200)
        self.assertEqual(self.count("SELECT COUNT(*) FROM projects WHERE id = ?", (pid,)), 0)
        project_events = self.audit_rows("project_id = ?", (pid,))
        self.assertTrue(project_events)
        self.assertTrue(all(r['project_name'] == 'Audit Trail Towers' for r in project_events))
        self.assertEqual(len([r for r in project_events if r['action_type'] == 'PROJECT_DELETED']), 1)
        shown = self.admin.get(f'/api/audit?project_id={pid}&page_size=200').json
        self.assertEqual(shown['total'], len(project_events))
        # a rejected delete is not recorded
        count = self.audit_count()
        self.assertEqual(self.exec.delete('/api/approvals/4').status_code, 403)
        self.assertEqual(self.audit_count(), count)

    def test_09_sign_in_events_and_lockout_are_recorded_without_secrets(self):
        user_id = self.user_id('legal_exec')
        _, res = self.signin('legal_exec', 'typed-wrong-password-1')
        self.assertEqual(res.status_code, 401)
        failed = self.audit_rows("action_type = 'LOGIN_FAILED'")
        self.assertEqual(len(failed), 1)
        self.assertEqual((failed[0]['actor_user_id'], failed[0]['category']), (user_id, 'AUTH'))
        # an unknown username is not recorded (it would only collect typos and passwords typed as usernames)
        self.signin('typed-password-as-username-77', 'whatever-123456')
        self.assertEqual(self.audit_count("action_type = 'LOGIN_FAILED'"), 1)
        signed_in = self.audit_count("action_type = 'LOGIN_SUCCESS' AND actor_user_id = ?", (user_id,))   # setUp signed in once
        client, res = self.signin('legal_exec', PASSWORDS['legal_exec'])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.audit_count("action_type = 'LOGIN_SUCCESS' AND actor_user_id = ?", (user_id,)), signed_in + 1)
        self.assertEqual(client.post('/api/auth/logout').status_code, 200)
        self.assertEqual(self.audit_count("action_type = 'LOGOUT' AND actor_user_id = ?", (user_id,)), 1)
        for i in range(auth.MAX_FAILED_LOGINS):
            self.signin('legal_exec', f'bad-attempt-{i}-xyz')
        self.assertEqual(self.audit_count("action_type = 'LOGIN_LOCKED' AND actor_user_id = ?", (user_id,)), 1)
        # No secret ever lands in the history.
        blob = ' '.join(' '.join(str(v) for v in r) for r in self.audit_rows())
        for secret in (*PASSWORDS.values(), 'typed-wrong-password-1', 'typed-password-as-username-77', 'bad-attempt-0-xyz'):
            self.assertNotIn(secret, blob)
        self.assertNotIn('scrypt:', blob)
        self.assertNotIn('pbkdf2:', blob)

    def test_10_document_download_view_and_delete_are_recorded(self):
        up = self.upload(self.exec, EXEC_APPROVAL, name='audit-proof.pdf')
        self.assertEqual(up.status_code, 201, up.get_data(as_text=True))
        doc = up.json['id']
        self.assertEqual(self.exec.get(f'/api/documents/{doc}/download').status_code, 200)
        self.assertEqual(self.manager.get(f'/api/documents/{doc}/preview').status_code, 200)
        self.assertEqual(self.manager.get(f'/api/documents/9999/download').status_code, 404)
        downloads = self.audit_rows("action_type = 'DOCUMENT_DOWNLOADED'")
        self.assertEqual(len(downloads), 1)
        self.assertEqual((downloads[0]['actor_role'], downloads[0]['category']), ('Legal Executive', 'DOCUMENT'))
        self.assertEqual(self.audit_count("action_type = 'DOCUMENT_VIEWED'"), 1)
        self.assertEqual(self.exec.delete(f'/api/documents/{doc}').status_code, 200)
        self.assertEqual(self.audit_count("action_type = 'DOCUMENT_DELETED'"), 1)
        self.assertGreaterEqual(self.audit_count("action_type LIKE 'DOCUMENT%' AND category = 'DOCUMENT'"), 4)

    def test_11_the_actor_comes_from_the_session_not_the_request(self):
        res = self.manager.patch(f'/api/approvals/{EXEC_APPROVAL}/assign', json={
            'assigned_to_id': self.user_id('legal_manager'), 'user_name': 'Mallory', 'user_role': 'Legal Manager',
            'actor_name': 'Mallory'})
        self.assertEqual(res.status_code, 200)
        rows = self.audit_rows("approval_id = ? AND action_type = 'ASSIGNMENT'", (EXEC_APPROVAL,))
        self.assertTrue(rows)
        self.assertTrue(all(r['actor_name'] != 'Mallory' for r in self.audit_rows()))
        self.assertEqual(rows[-1]['actor_name'], 'Pooja Nambiar')

    def test_12_reminder_runs_are_recorded_as_system_events(self):
        self.assertEqual(self.admin.post('/api/notifications/run-check').status_code, 200)
        runs = self.audit_rows("action_type = 'NOTIFICATION_CHECK_RUN'")
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]['category'], 'SYSTEM')
        self.assertIn(runs[0]['category'], [c['id'] for c in self.manager.get('/api/audit').json['facets']['categories']])

    def test_13_a_failed_audit_write_rolls_back_the_change(self):
        users_before = self.count("SELECT COUNT(*) FROM users")
        with mock.patch.object(audit, 'record', side_effect=RuntimeError('audit unavailable')):
            try:
                status = self.admin.post('/api/users', json={'name': 'Ghost User', 'email': 'ghost@example.test',
                                                             'role': 'Legal Executive'}).status_code
            except RuntimeError:
                status = 500
        self.assertEqual(status, 500)
        self.assertEqual(self.count("SELECT COUNT(*) FROM users"), users_before)


# ============================================================================
# USER AND ROLE MANAGEMENT
# ============================================================================
class TestUserManagement(ImprovementCase):
    def test_01_only_a_legal_manager_manages_users(self):
        body = {'name': 'Nope Person', 'email': 'nope@example.test', 'role': 'Legal Executive'}
        target = EXEC_ID
        self.assertEqual(self.exec.post('/api/users', json=body).status_code, 403)
        self.assertEqual(self.exec.patch(f'/api/users/{target}', json={'name': 'X'}).status_code, 403)
        self.assertEqual(self.exec.post(f'/api/users/{target}/deactivate', json={}).status_code, 403)
        self.assertEqual(self.exec.post(f'/api/users/{target}/activate', json={}).status_code, 403)
        self.assertEqual(self.exec.post(f'/api/users/{target}/reset-password', json={}).status_code, 403)
        self.assertEqual(self.exec.post(f'/api/users/{target}/unlock', json={}).status_code, 403)
        for method, url in (('post', '/api/users'), ('patch', f'/api/users/{target}'),
                            ('post', f'/api/users/{target}/reset-password')):
            self.assertEqual(getattr(self.anonymous(), method)(url, json={}).status_code, 401)
        # Legal Manager (admin username and legal_manager) may create users.
        self.assertEqual(self.manager.post('/api/users', json={
            'name': 'Allowed Person', 'email': 'allowed.person@example.test', 'role': 'Legal Executive'}).status_code, 201)
        self.assertEqual(self.count("SELECT COUNT(*) FROM users WHERE email = 'nope@example.test'"), 0)

    def test_02_directory_shows_account_state_only_to_a_legal_manager(self):
        for client in (self.admin, self.manager):
            listing = client.get('/api/users').json
            self.assertTrue(all({'username', 'has_login', 'locked', 'must_change_password', 'last_login_at'} <= set(u)
                                for u in listing))
            self.assertTrue(any(u['username'] == 'legal_exec' and u['has_login'] for u in listing))
            self.assertTrue(any(not u['has_login'] for u in listing))                # employees without a sign-in
        for u in self.exec.get('/api/users').json:
            self.assertFalse({'username', 'has_login', 'locked', 'must_change_password', 'last_login_at'} & set(u))

    def test_03_add_an_employee_without_a_sign_in(self):
        created = self.add_user(role='Legal Executive', name='Ravi Kiran', email='ravi@example.test')
        self.assertNotIn('temporary_password', created)
        row = self.one("SELECT * FROM users WHERE id = ?", (created['id'],))
        self.assertEqual((row['role'], row['avatar'], row['active'], row['password_hash']), ('Legal Executive', 'RK', 1, None))
        event = self.audit_rows("action_type = 'USER_CREATED'")[-1]
        self.assertEqual((event['category'], event['entity_id']), ('USER', created['id']))

    def test_04_add_an_employee_with_a_one_time_password(self):
        created = self.add_user(username='new.exec', email='new.exec@example.test')
        password = created['temporary_password']
        self.assertGreaterEqual(len(password), auth.MIN_PASSWORD_LENGTH)
        self.assertTrue(created['must_change_password'])
        row = self.one("SELECT * FROM users WHERE id = ?", (created['id'],))
        self.assertNotEqual(row['password_hash'], password)
        self.assertEqual(row['must_change_password'], 1)
        # shown once: never in the directory, never in the audit history
        self.assertNotIn(password, self.admin.get('/api/users').get_data(as_text=True))
        self.assertNotIn(password, ' '.join(' '.join(str(v) for v in r) for r in self.audit_rows()))
        client, res = self.signin('new.exec', password)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json['user']['must_change_password'])
        # an admin-chosen password works too, and is checked for strength
        bad = self.admin.post('/api/users', json={'name': 'Weak One', 'email': 'weak@example.test', 'role': 'Legal Executive',
                                                  'username': 'weak.one', 'password': 'abc'})
        self.assertEqual(bad.status_code, 400)
        self.assertIn('password', bad.json['field_errors'])
        chosen = self.add_user(username='chosen.one', password=ANOTHER_PASSWORD, email='chosen@example.test')
        self.assertEqual(self.signin('chosen.one', ANOTHER_PASSWORD)[1].status_code, 200)
        self.assertEqual(chosen['temporary_password'], ANOTHER_PASSWORD)

    def test_05_creation_is_validated(self):
        base = {'name': 'Valid Name', 'email': 'valid@example.test', 'role': 'Legal Executive'}
        cases = [
            ({'name': ''}, 'name'), ({'name': 'x' * 101}, 'name'), ({'name': 5}, 'name'),
            ({'email': 'not-an-email'}, 'email'), ({'email': ''}, 'email'),
            ({'email': 'admin@example.test'}, None),          # filled in below once a duplicate exists
            ({'role': 'Superuser'}, 'role'), ({'role': None}, 'role'),
            ({'phone': 'call me maybe'}, 'phone'),
            ({'username': 'a b'}, 'username'), ({'username': 'ab'}, 'username'),
            ({'username': 'legal_exec'}, 'username'), ({'username': 'LEGAL_EXEC'}, 'username'),
        ]
        existing_email = self.one("SELECT email FROM users WHERE id = 1")['email']
        cases[5] = ({'email': existing_email.upper()}, 'email')
        before = self.count("SELECT COUNT(*) FROM users")
        for change, field in cases:
            res = self.admin.post('/api/users', json={**base, **change})
            self.assertEqual(res.status_code, 400, change)
            self.assertIn(field, res.json['field_errors'], change)
        self.assertEqual(self.admin.post('/api/users', json=['x']).status_code, 400)
        self.assertEqual(self.admin.post('/api/users', json={}).status_code, 400)
        self.assertEqual(self.count("SELECT COUNT(*) FROM users"), before)

    def test_06_edit_details_and_role(self):
        created = self.add_user(role='Legal Executive', name='Asha Rao', email='asha@example.test')
        uid = created['id']
        res = self.admin.patch(f'/api/users/{uid}', json={'name': 'Asha Menon', 'department': 'Compliance',
                                                          'phone': '+91 98765 43210'})
        self.assertEqual(res.status_code, 200)
        row = self.one("SELECT * FROM users WHERE id = ?", (uid,))
        self.assertEqual((row['name'], row['department'], row['phone'], row['avatar']),
                         ('Asha Menon', 'Compliance', '+91 98765 43210', 'AM'))
        event = self.audit_rows("action_type = 'USER_UPDATED'")[-1]
        self.assertIn('Asha Menon', event['summary'])
        self.assertEqual(self.admin.patch(f'/api/users/{uid}', json={}).status_code, 400)          # nothing to change
        self.assertEqual(self.admin.patch(f'/api/users/{uid}', json={'name': 'Asha Menon'}).json['message'], 'No changes.')
        self.assertEqual(self.admin.patch(f'/api/users/{uid}', json={'email': 'bad'}).status_code, 400)
        self.assertEqual(self.admin.patch(f'/api/users/{uid}', json={'role': 'Boss'}).status_code, 400)
        self.assertEqual(self.admin.patch('/api/users/9999', json={'name': 'X'}).status_code, 404)
        taken = self.one("SELECT email FROM users WHERE id = 1")['email']
        self.assertEqual(self.admin.patch(f'/api/users/{uid}', json={'email': taken}).status_code, 400)
        res = self.admin.patch(f'/api/users/{uid}', json={'role': 'Legal Manager'})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.one("SELECT role FROM users WHERE id = ?", (uid,))['role'], 'Legal Manager')
        event = self.audit_rows("action_type = 'USER_ROLE_CHANGED'")[-1]
        self.assertEqual((event['old_value'], event['new_value'], event['category']), ('Legal Executive', 'Legal Manager', 'USER'))

    def test_07_a_role_change_ends_sessions_and_notifies_the_person(self):
        created = self.add_user(username='moving.on', email='moving@example.test', password=ANOTHER_PASSWORD)
        uid = created['id']
        self.execute("UPDATE users SET must_change_password = 0 WHERE id = ?", (uid,))
        client, res = self.signin('moving.on', ANOTHER_PASSWORD)
        self.assertEqual(client.get('/api/auth/me').json['authenticated'], True)
        self.assertEqual(self.admin.patch(f'/api/users/{uid}', json={'role': 'Legal Manager'}).status_code, 200)
        self.assertEqual(client.get('/api/auth/me').json['authenticated'], False)
        again, res = self.signin('moving.on', ANOTHER_PASSWORD)
        self.assertEqual(res.json['user']['role'], 'Legal Manager')
        inbox = again.get('/api/notifications').json
        mine = [n for n in inbox['notifications'] if n['category'] == 'ACCOUNT']
        self.assertEqual(len(mine), 1)
        self.assertIn('Legal Executive', mine[0]['message'])
        self.assertIn('Legal Manager', mine[0]['message'])

    def test_08_nobody_can_change_deactivate_or_reset_themselves(self):
        me = self.user_id('admin')
        self.assertEqual(self.admin.patch(f'/api/users/{me}', json={'role': 'Legal Executive'}).status_code, 409)
        self.assertEqual(self.admin.post(f'/api/users/{me}/deactivate', json={}).status_code, 409)
        self.assertEqual(self.admin.post(f'/api/users/{me}/reset-password', json={}).status_code, 409)
        self.assertEqual(self.one("SELECT role, active FROM users WHERE id = ?", (me,))['role'], 'Legal Manager')
        # editing one's own name is fine
        self.assertEqual(self.admin.patch(f'/api/users/{me}', json={'department': 'Legal'}).status_code, 200)

    def test_09_there_is_always_an_active_legal_manager(self):
        created = self.add_user(role='Legal Manager', username='second.manager', password=ANOTHER_PASSWORD,
                                email='second@example.test')
        second_id = created['id']
        hubs = [r['id'] for r in self.rows("SELECT id FROM locations WHERE COALESCE(is_hub, 0) = 1")]
        self.assertEqual(self.admin.put(f'/api/users/{second_id}/locations',
                                        json={'location_ids': hubs}).status_code, 200)
        self.execute("UPDATE users SET must_change_password = 0 WHERE id = ?", (second_id,))
        second, res = self.signin('second.manager', ANOTHER_PASSWORD)
        self.assertEqual(res.status_code, 200)
        first_id = self.user_id('admin')
        # Demote the other Legal Managers so only the new one remains active as LM ...
        for uid in [r['id'] for r in self.rows(
                "SELECT id FROM users WHERE role = 'Legal Manager' AND active = 1 AND id != ?", (second_id,))]:
            self.assertEqual(second.patch(f'/api/users/{uid}', json={'role': 'Legal Executive'}).status_code, 200, uid)
        # ... and now cannot demote/deactivate themself (last_manager).
        demote = second.patch(f'/api/users/{second_id}', json={'role': 'Legal Executive'})
        self.assertEqual(demote.status_code, 409)
        self.assertEqual(demote.json['code'], 'last_manager')
        self.assertEqual(second.post(f'/api/users/{second_id}/deactivate', json={}).status_code, 409)
        self.assertEqual(self.count("SELECT COUNT(*) FROM users WHERE role = 'Legal Manager' AND active = 1"), 1)
        with app.test_request_context():
            conn = get_db_connection()
            try:
                self.assertEqual(accounts._active_manager_count(conn, second_id), 0)
                self.assertEqual(accounts._active_manager_count(conn, first_id), 1)
            finally:
                conn.close()

    def test_10_deactivation_needs_a_decision_about_open_approvals(self):
        before_open = self.open_count(EXEC_ID)
        self.assertGreater(before_open, 0)
        res = self.admin.post(f'/api/users/{EXEC_ID}/deactivate', json={})
        self.assertEqual(res.status_code, 409)
        self.assertEqual((res.json['code'], res.json['open_approvals']), ('open_approvals', before_open))
        self.assertEqual(self.one("SELECT active FROM users WHERE id = ?", (EXEC_ID,))['active'], 1)
        manager_id = self.user_id('legal_manager')
        for bad in (EXEC_ID, 9999, 9998, 'abc', True):
            res = self.admin.post(f'/api/users/{EXEC_ID}/deactivate', json={'reassign_to_id': bad})
            self.assertEqual(res.status_code, 400, bad)
        self.assertEqual(self.open_count(EXEC_ID), before_open)
        manager_open = self.open_count(manager_id)
        res = self.admin.post(f'/api/users/{EXEC_ID}/deactivate', json={'reassign_to_id': manager_id})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json['reassigned'], before_open)
        self.assertEqual(self.open_count(EXEC_ID), 0)
        self.assertEqual(self.open_count(manager_id), manager_open + before_open)
        self.assertEqual(self.row(EXEC_APPROVAL)['assigned_to_name'], 'Pooja Nambiar')
        self.assertEqual(self.logs(EXEC_APPROVAL, 'ASSIGNMENT') >= 1, True)
        user = self.one("SELECT * FROM users WHERE id = ?", (EXEC_ID,))
        self.assertEqual((user['active'], user['must_change_password']), (0, 0))
        self.assertTrue(user['deactivated_at'])
        note = self.notifications(user_id=manager_id, like='%REASSIGNED TO YOU%')
        self.assertEqual(len(note), 1)
        self.assertEqual(self.audit_rows("action_type = 'USER_DEACTIVATED'")[-1]['entity_id'], EXEC_ID)
        # the old session and the password no longer work; history still names the person
        self.assertEqual(self.exec.get('/api/approvals').status_code, 401)
        self.assertEqual(self.signin('legal_exec', PASSWORDS['legal_exec'])[1].status_code, 401)
        self.assertEqual(self.admin.post(f'/api/users/{EXEC_ID}/deactivate', json={}).status_code, 409)   # already inactive
        self.assertTrue(any(u['id'] == EXEC_ID and u['active'] == 0 for u in self.admin.get('/api/users').json))

    def test_11_open_approvals_can_be_left_unassigned(self):
        before_open = self.open_count(EXEC_ID)
        res = self.admin.post(f'/api/users/{EXEC_ID}/deactivate', json={'unassign': True})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json['reassigned'], before_open)
        row = self.row(EXEC_APPROVAL)
        self.assertIsNone(row['assigned_to_id'])
        self.assertIsNone(row['assigned_to_name'])
        # finished approvals keep their historical assignee
        self.assertEqual(self.count("SELECT COUNT(*) FROM approvals WHERE assigned_to_id = ?", (EXEC_ID,)),
                         self.count("SELECT COUNT(*) FROM approvals WHERE assigned_to_id = ? "
                                    "AND current_status IN ('Approved', 'Rejected')", (EXEC_ID,)))

    def test_12_deactivated_accounts_cannot_be_given_work_and_can_be_reactivated(self):
        self.assertEqual(self.admin.post(f'/api/users/{EXEC_ID}/deactivate', json={'unassign': True}).status_code, 200)
        res = self.manager.patch(f'/api/approvals/{EXEC_APPROVAL}/assign', json={'assigned_to_id': EXEC_ID})
        self.assertEqual(res.status_code, 400)
        self.assertIn('deactivated', res.json['error'])
        self.assertEqual(self.manager.patch(f'/api/approvals/{EXEC_APPROVAL}/assign',
                                            json={'assigned_to_id': 9998}).status_code, 400)
        self.assertEqual(self.manager.patch(f'/api/approvals/{EXEC_APPROVAL}/assign', json={'assigned_to_id': 9999}).status_code, 400)
        self.assertEqual(self.admin.post(f'/api/users/{EXEC_ID}/activate', json={}).status_code, 200)
        self.assertEqual(self.admin.post(f'/api/users/{EXEC_ID}/activate', json={}).status_code, 409)
        self.assertEqual(self.signin('legal_exec', PASSWORDS['legal_exec'])[1].status_code, 200)
        self.assertEqual(self.manager.patch(f'/api/approvals/{EXEC_APPROVAL}/assign',
                                            json={'assigned_to_id': EXEC_ID}).status_code, 200)
        self.assertEqual(self.audit_rows("action_type = 'USER_REACTIVATED'")[-1]['entity_id'], EXEC_ID)
        self.assertEqual(self.admin.post('/api/users/9999/deactivate', json={}).status_code, 404)
        self.assertEqual(self.admin.post('/api/users/9999/activate', json={}).status_code, 404)

    def test_13_retired_roles_are_refused_and_promotion_ends_sessions(self):
        refused = self.admin.patch(f'/api/users/{EXEC_ID}', json={'role': 'Management'})
        self.assertEqual(refused.status_code, 400)
        self.assertIn('role', refused.json.get('field_errors', {}))
        refused_admin = self.admin.patch(f'/api/users/{EXEC_ID}', json={'role': 'Admin'})
        self.assertEqual(refused_admin.status_code, 400)
        before_open = self.open_count(EXEC_ID)
        res = self.admin.patch(f'/api/users/{EXEC_ID}', json={'role': 'Legal Manager'})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.open_count(EXEC_ID), before_open)   # both roles may hold work
        self.assertEqual(self.one("SELECT role FROM users WHERE id = ?", (EXEC_ID,))['role'], 'Legal Manager')
        self.assertEqual(self.exec.get('/api/approvals').status_code, 401)             # sessions ended

    def test_14_reset_password_forces_a_change_before_anything_else(self):
        res = self.admin.post(f'/api/users/{EXEC_ID}/reset-password', json={})
        self.assertEqual(res.status_code, 200)
        temp = res.json['temporary_password']
        self.assertEqual(res.json['username'], 'legal_exec')
        self.assertEqual(self.exec.get('/api/approvals').status_code, 401)             # old sessions ended
        self.assertEqual(self.signin('legal_exec', PASSWORDS['legal_exec'])[1].status_code, 401)
        client, login = self.signin('legal_exec', temp)
        self.assertEqual(login.status_code, 200)
        self.assertTrue(login.json['user']['must_change_password'])
        # every other action is refused until the password is changed ...
        for url in ('/api/approvals', '/api/stats', '/api/notifications', '/api/users', '/api/documents'):
            res = client.get(url)
            self.assertEqual(res.status_code, 403, url)
            self.assertEqual(res.json['code'], 'password_change_required')
        self.assertEqual(client.post('/api/approvals', json={'project_id': 1, 'authority_id': 1,
                                                             'approval_type': 'x'}).status_code, 403)
        self.assertTrue(client.get('/api/auth/me').json['authenticated'])
        # ... and the change itself is checked
        change = '/api/auth/change-password'
        self.assertEqual(client.post(change, json={'current_password': 'wrong-current-pw', 'new_password': NEW_PASSWORD}).status_code, 400)
        self.assertEqual(client.post(change, json={'current_password': temp, 'new_password': 'abc'}).status_code, 400)
        self.assertEqual(client.post(change, json={'current_password': temp, 'new_password': temp}).status_code, 400)
        self.assertEqual(client.post(change, json={'new_password': NEW_PASSWORD}).status_code, 400)
        self.assertEqual(client.post(change, json={'current_password': temp}).status_code, 400)
        self.assertEqual(client.get('/api/approvals').status_code, 403)
        ok = client.post(change, json={'current_password': temp, 'new_password': NEW_PASSWORD})
        self.assertEqual(ok.status_code, 200, ok.get_data(as_text=True))
        self.assertEqual(client.get('/api/approvals').status_code, 200)
        self.assertEqual(self.one("SELECT must_change_password FROM users WHERE id = ?", (EXEC_ID,))[0], 0)
        self.assertEqual(self.signin('legal_exec', temp)[1].status_code, 401)
        again, res = self.signin('legal_exec', NEW_PASSWORD)
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json['user']['must_change_password'])
        actions = [r['action_type'] for r in self.audit_rows("category = 'USER' OR action_type = 'PASSWORD_CHANGED'")]
        self.assertIn('PASSWORD_RESET', actions)
        self.assertIn('PASSWORD_CHANGED', actions)
        blob = ' '.join(' '.join(str(v) for v in r) for r in self.audit_rows())
        for secret in (temp, NEW_PASSWORD):
            self.assertNotIn(secret, blob)

    def test_15_changing_a_password_ends_the_other_sessions_only(self):
        second = self.as_user('legal_exec')
        mine = self.as_user('legal_exec')
        res = mine.post('/api/auth/change-password', json={'current_password': PASSWORDS['legal_exec'],
                                                           'new_password': NEW_PASSWORD})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(mine.get('/api/auth/me').json['authenticated'], True)
        self.assertEqual(second.get('/api/auth/me').json['authenticated'], False)
        self.assertEqual(self.signin('legal_exec', PASSWORDS['legal_exec'])[1].status_code, 401)
        self.assertEqual(self.signin('legal_exec', NEW_PASSWORD)[1].status_code, 200)
        self.assertEqual(self.anonymous().post('/api/auth/change-password', json={}).status_code, 401)

    def test_16_wrong_current_passwords_count_towards_the_lockout(self):
        client = self.as_user('legal_exec')
        for _ in range(auth.MAX_FAILED_LOGINS):
            res = client.post('/api/auth/change-password', json={'current_password': 'not-it-at-all', 'new_password': NEW_PASSWORD})
        self.assertEqual(res.status_code, 400)
        locked = client.post('/api/auth/change-password', json={'current_password': PASSWORDS['legal_exec'],
                                                                'new_password': NEW_PASSWORD})
        self.assertEqual(locked.status_code, 429)
        self.assertEqual(self.signin('legal_exec', PASSWORDS['legal_exec'])[1].status_code, 429)
        self.assertEqual(self.audit_count("action_type = 'LOGIN_LOCKED' AND actor_user_id = ?", (EXEC_ID,)), 1)

    def test_17_create_a_sign_in_for_an_employee_who_has_none(self):
        created = self.add_user(role='Legal Executive', name='No Login Yet', email='nologin@example.test')
        uid = created['id']
        res = self.admin.post(f'/api/users/{uid}/reset-password', json={})
        self.assertEqual(res.status_code, 400)
        self.assertIn('username', res.json['field_errors'])
        res = self.admin.post(f'/api/users/{uid}/reset-password', json={'username': 'legal_exec'})
        self.assertEqual(res.status_code, 400)                                           # taken
        res = self.admin.post(f'/api/users/{uid}/reset-password', json={'username': 'no.login'})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.signin('no.login', res.json['temporary_password'])[1].status_code, 200)
        self.assertEqual(self.audit_rows("action_type = 'LOGIN_CREATED'")[-1]['entity_id'], uid)
        self.admin.post(f'/api/users/{uid}/deactivate', json={'unassign': True})
        self.assertEqual(self.admin.post(f'/api/users/{uid}/reset-password', json={}).status_code, 409)   # inactive

    def test_18_unlock_a_locked_account(self):
        for i in range(auth.MAX_FAILED_LOGINS):
            self.signin('legal_exec', f'guess-{i}-wrong')
        locked_user_id = EXEC_ID
        locked = {u['id']: u for u in self.admin.get('/api/users').json}[locked_user_id]
        self.assertTrue(locked['locked'])
        self.assertEqual(self.signin('legal_exec', PASSWORDS['legal_exec'])[1].status_code, 429)
        # Legal Managers are told, once
        admin_notes = [n for n in self.admin.get('/api/notifications?category=ACCOUNT').json['notifications']
                       if n['title'].startswith('ACCOUNT LOCKED')]
        self.assertEqual(len(admin_notes), 1)
        self.assertEqual(self.admin.post(f'/api/users/{locked_user_id}/unlock', json={}).status_code, 200)
        self.assertEqual(self.signin('legal_exec', PASSWORDS['legal_exec'])[1].status_code, 200)
        self.assertEqual(self.admin.post(f'/api/users/{locked_user_id}/unlock', json={}).status_code, 409)       # not locked
        self.assertEqual(self.audit_rows("action_type = 'USER_UNLOCKED'")[-1]['entity_id'], locked_user_id)
        self.assertEqual(self.admin.post('/api/users/9999/unlock', json={}).status_code, 404)

    def test_19_roles_and_permission_matrix(self):
        for client in (self.admin, self.manager, self.exec):
            self.assertEqual(client.get('/api/roles').status_code, 200)
        self.assertEqual(self.anonymous().get('/api/roles').status_code, 401)
        data = self.admin.get('/api/roles').json
        self.assertEqual([r['name'] for r in data['roles']], ['Legal Manager', 'Legal Executive'])
        self.assertTrue(all(r['description'] for r in data['roles']))
        counts = {r['name']: r['active_users'] for r in data['roles']}
        self.assertEqual(counts, {role: self.count("SELECT COUNT(*) FROM users WHERE role = ? AND active = 1", (role,))
                                  for role in counts})
        matrix = {row['capability']: row['roles'] for row in data['permissions']}
        all_roles = {'Legal Manager', 'Legal Executive'}
        self.assertEqual({r for r, ok in matrix['View the dashboard'].items() if ok}, all_roles)
        self.assertEqual({r for r, ok in matrix['Add users, change roles, deactivate, reset passwords, unlock'].items() if ok},
                         {'Legal Manager'})
        self.assertEqual({r for r, ok in matrix['View and export the audit history'].items() if ok}, {'Legal Manager'})
        self.assertEqual({r for r, ok in matrix['Approve or reject an expedite request'].items() if ok}, {'Legal Manager'})
        self.assertTrue(matrix['Upload documents']['Legal Manager'])
        self.assertTrue(matrix['Upload documents']['Legal Executive'])

    def test_20_the_permission_matrix_covers_every_rule_and_matches_real_behaviour(self):
        covered = {rule for _, _, rules, _, _ in accounts.CAPABILITIES for rule in rules}
        missing = set(auth.ACCESS_RULES) - covered
        # login, session lookup and logout need no rule; everything else must appear in the table
        self.assertEqual(missing, set(), 'Capabilities missing from the permission matrix')
        self.assertEqual(covered - set(auth.ACCESS_RULES), set(), 'Matrix refers to rules that do not exist')
        # the matrix is derived from the real rules, so a role it says is refused really is refused
        refused_users = {role for role, ok in {row['capability']: row['roles'] for row in
                                               self.admin.get('/api/roles').json['permissions']}[
            'Add users, change roles, deactivate, reset passwords, unlock'].items() if not ok}
        self.assertEqual(refused_users, {'Legal Executive'})
        self.assertEqual(self.exec.post('/api/users', json={}).status_code, 403)
        self.assertEqual(self.manager.post('/api/users', json={}).status_code, 400)


# ============================================================================
# NOTIFICATIONS
# ============================================================================
class TestNotificationInbox(ImprovementCase):
    def setUp(self):
        super().setUp()
        self.execute("DELETE FROM notifications")        # a known inbox, whatever the seed contained
        self._n = 0
        self.exec_id = self.user_id('legal_exec')
        self.manager_id = self.user_id('legal_manager')
        self.admin_id = self.user_id('admin')

    def note(self, recipient, title='Note', kind='INFO', reminder_type=None, approval_id=None, is_read=0, message='Body'):
        self._n += 1
        if recipient is None and approval_id is None:
            approval_id = 2        # a general notice about someone else's approval: supervisors see it, the executive does not
        conn = _db()
        cur = conn.execute("""INSERT INTO notifications (title, message, type, approval_id, is_read, created_at,
                              recipient_user_id, reminder_type) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                           (title, message, kind, approval_id, is_read, f'2026-11-18 10:{self._n:02d}:00', recipient, reminder_type))
        conn.commit()
        nid = cur.lastrowid
        conn.close()
        return nid

    def inbox(self, client, query=''):
        res = client.get('/api/notifications' + (('?' + query) if query else ''))
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        return res.json

    def titles(self, client, query=''):
        return [n['title'] for n in self.inbox(client, query)['notifications']]

    def seed_exec_inbox(self):
        return {
            'due': self.note(self.exec_id, 'Due soon', 'WARNING', 'DUE_DATE', EXEC_APPROVAL),
            'overdue': self.note(self.exec_id, 'Overdue now', 'URGENT', 'DUE_DATE', EXEC_APPROVAL),
            'renewal': self.note(self.exec_id, 'Renewal soon', 'WARNING', 'RENEWAL_DUE', 7),
            'expiry': self.note(self.exec_id, 'Expiry soon', 'INFO', 'VALIDITY_EXPIRY', 7),
            'flow': self.note(self.exec_id, 'Assigned to you', 'INFO', None, EXEC_APPROVAL),
            'summary': self.note(self.exec_id, 'Daily summary', 'INFO', 'SUMMARY'),
            'acct': self.note(self.exec_id, 'Role changed', 'WARNING', 'ACCOUNT'),
        }

    def test_01_categories_counts_and_filters(self):
        ids = self.seed_exec_inbox()
        data = self.inbox(self.exec)
        self.assertEqual(data['total'], 7)
        self.assertEqual(data['unread_count'], 7)
        self.assertEqual(data['unread_by_category'], {'DEADLINE': 2, 'RENEWAL': 2, 'WORKFLOW': 1, 'SUMMARY': 1, 'ACCOUNT': 1})
        self.assertEqual({n['id']: n['category'] for n in data['notifications']},
                         {ids['due']: 'DEADLINE', ids['overdue']: 'DEADLINE', ids['renewal']: 'RENEWAL',
                          ids['expiry']: 'RENEWAL', ids['flow']: 'WORKFLOW', ids['summary']: 'SUMMARY', ids['acct']: 'ACCOUNT'})
        self.assertEqual(sorted(self.titles(self.exec, 'category=DEADLINE')), ['Due soon', 'Overdue now'])
        self.assertEqual(sorted(self.titles(self.exec, 'category=renewal')), ['Expiry soon', 'Renewal soon'])
        self.assertEqual(self.titles(self.exec, 'type=URGENT'), ['Overdue now'])
        self.assertEqual(self.titles(self.exec, 'q=assigned'), ['Assigned to you'])
        self.assertEqual(self.inbox(self.exec, 'category=DEADLINE&type=URGENT')['total'], 1)
        self.assertEqual(self.inbox(self.exec, 'q=%25')['total'], 0)
        for bad in ('category=NOPE', 'type=LOUD'):
            self.assertEqual(self.exec.get('/api/notifications?' + bad).status_code, 400, bad)
        self.assertEqual(self.anonymous().get('/api/notifications').status_code, 401)

    def test_02_paging(self):
        for i in range(25):
            self.note(self.exec_id, f'Item {i:02d}')
        first = self.inbox(self.exec, 'limit=10')
        self.assertEqual((first['total'], len(first['notifications']), first['has_more']), (25, 10, True))
        third = self.inbox(self.exec, 'limit=10&offset=20')
        self.assertEqual((len(third['notifications']), third['has_more']), (5, False))
        ids = [n['id'] for p in (first, self.inbox(self.exec, 'limit=10&offset=10'), third) for n in p['notifications']]
        self.assertEqual(len(set(ids)), 25)
        self.assertEqual(self.titles(self.exec, 'limit=1'), ['Item 24'])               # newest first
        self.assertEqual(len(self.inbox(self.exec, 'limit=0')['notifications']), 1)     # clamped, never an error
        self.assertEqual(len(self.inbox(self.exec, 'limit=9999')['notifications']), 25)
        self.assertEqual(len(self.inbox(self.exec, 'limit=abc')['notifications']), 25)
        self.assertEqual(first['unread_count'], 25)                                     # counts ignore paging

    def test_03_mark_read_and_unread_is_per_person(self):
        shared = self.note(None, 'Shared notice', 'INFO')                               # a general notice: admin and manager
        mine = self.note(self.exec_id, 'Mine')
        self.assertEqual(self.exec.patch(f'/api/notifications/{mine}/read').status_code, 200)
        data = self.inbox(self.exec)
        self.assertEqual(data['unread_count'], 0)
        self.assertEqual(self.titles(self.exec, 'filter=unread'), [])
        self.assertEqual(self.exec.patch(f'/api/notifications/{mine}/unread').status_code, 200)
        self.assertEqual(self.titles(self.exec, 'filter=unread'), ['Mine'])
        self.assertEqual(self.inbox(self.exec)['unread_count'], 1)
        # a shared notice read by the manager is still unread for the admin
        self.assertEqual(self.manager.patch(f'/api/notifications/{shared}/read').status_code, 200)
        self.assertEqual(self.inbox(self.manager)['unread_count'], 0)
        self.assertEqual(self.inbox(self.admin)['unread_count'], 1)
        # marking unread twice, or something never read, is harmless
        self.assertEqual(self.manager.patch(f'/api/notifications/{shared}/unread').status_code, 200)
        self.assertEqual(self.manager.patch(f'/api/notifications/{shared}/unread').status_code, 200)
        self.assertEqual(self.inbox(self.manager)['unread_count'], 1)
        self.assertEqual(self.exec.patch('/api/notifications/9999/unread').status_code, 404)

    def test_04_unread_overrides_the_legacy_read_flag_for_one_user_only(self):
        legacy = self.note(None, 'Old notice', 'INFO', is_read=1)
        self.assertEqual(self.inbox(self.manager)['unread_count'], 0)
        self.assertEqual(self.manager.patch(f'/api/notifications/{legacy}/unread').status_code, 200)
        self.assertEqual(self.titles(self.manager, 'filter=unread'), ['Old notice'])
        self.assertEqual(self.inbox(self.admin)['unread_count'], 0)                     # the admin's view is untouched
        self.assertEqual(self.manager.patch(f'/api/notifications/{legacy}/read').status_code, 200)
        self.assertEqual(self.inbox(self.manager)['unread_count'], 0)

    def test_05_people_only_reach_their_own_notifications(self):
        others = self.note(self.manager_id, 'For the manager')
        mine = self.note(self.exec_id, 'For the exec')
        for url in (f'/api/notifications/{others}/read', f'/api/notifications/{others}/unread'):
            self.assertEqual(self.exec.patch(url).status_code, 404, url)
        self.assertEqual(self.exec.delete(f'/api/notifications/{others}').status_code, 404)
        self.assertEqual(self.titles(self.exec), ['For the exec'])
        self.assertEqual(self.titles(self.manager), ['For the manager'])
        self.assertEqual(self.exec.delete(f'/api/notifications/{mine}').status_code, 200)
        self.assertEqual(self.count("SELECT COUNT(*) FROM notification_dismissals WHERE notification_id = ?", (others,)), 0)

    def test_06_dismiss_removes_it_for_that_person_only_and_it_stays_dismissed(self):
        shared = self.note(None, 'Shared notice')
        self.assertEqual(self.manager.delete(f'/api/notifications/{shared}').status_code, 200)
        self.assertEqual(self.titles(self.manager), [])
        self.assertEqual(self.titles(self.admin), ['Shared notice'])
        self.assertEqual(self.inbox(self.manager)['unread_count'], 0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM notifications WHERE id = ?", (shared,)), 1)   # kept for de-duplication
        self.assertEqual(self.manager.delete(f'/api/notifications/{shared}').status_code, 200)         # harmless twice
        self.assertEqual(self.manager.patch(f'/api/notifications/{shared}/read').status_code, 200)
        self.assertEqual(self.titles(self.manager), [])
        self.assertEqual(self.manager.delete('/api/notifications/9999').status_code, 404)
        # re-running the reminder check does not bring dismissed reminders back
        before = self.count("SELECT COUNT(*) FROM notifications")
        self.admin.post('/api/notifications/run-check')
        self.admin.post('/api/notifications/run-check')
        first_run = self.count("SELECT COUNT(*) FROM notifications")
        self.admin.post('/api/notifications/run-check')
        self.assertEqual(self.count("SELECT COUNT(*) FROM notifications"), first_run)
        self.assertGreaterEqual(first_run, before)
        self.assertNotIn('Shared notice', self.titles(self.manager))

    def test_07_clear_read_and_mark_all_read(self):
        ids = self.seed_exec_inbox()
        for key in ('due', 'flow'):
            self.exec.patch(f"/api/notifications/{ids[key]}/read")
        cleared = self.exec.post('/api/notifications/clear-read')
        self.assertEqual((cleared.status_code, cleared.json['cleared']), (200, 2))
        data = self.inbox(self.exec)
        self.assertEqual((data['total'], data['unread_count']), (5, 5))
        self.assertEqual(self.exec.post('/api/notifications/clear-read').json['cleared'], 0)
        self.assertEqual(self.exec.post('/api/notifications/mark-all-read').status_code, 200)
        self.assertEqual(self.inbox(self.exec)['unread_count'], 0)
        self.assertEqual(self.inbox(self.exec)['total'], 5)
        self.assertEqual(self.exec.post('/api/notifications/clear-read').json['cleared'], 5)
        self.assertEqual(self.inbox(self.exec)['total'], 0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM notifications"), 7)           # nothing was deleted
        self.assertEqual(self.anonymous().post('/api/notifications/clear-read').status_code, 401)

    def test_08_preferences_hide_but_never_delete_and_urgent_always_shows(self):
        self.seed_exec_inbox()
        prefs = self.exec.get('/api/notifications/preferences').json
        self.assertEqual([p['category'] for p in prefs['preferences']], ['DEADLINE', 'RENEWAL', 'WORKFLOW', 'SUMMARY', 'ACCOUNT'])
        self.assertTrue(all(p['enabled'] and p['label'] and p['description'] for p in prefs['preferences']))
        res = self.exec.put('/api/notifications/preferences', json={'preferences': {'DEADLINE': False, 'SUMMARY': False}})
        self.assertEqual(res.status_code, 200)
        self.assertEqual({p['category']: p['enabled'] for p in res.json['preferences']},
                         {'DEADLINE': False, 'RENEWAL': True, 'WORKFLOW': True, 'SUMMARY': False, 'ACCOUNT': True})
        data = self.inbox(self.exec)
        self.assertEqual(sorted(n['title'] for n in data['notifications']),
                         ['Assigned to you', 'Expiry soon', 'Overdue now', 'Renewal soon', 'Role changed'])  # urgent overdue stays
        self.assertEqual(data['unread_count'], 5)
        self.assertEqual(self.count("SELECT COUNT(*) FROM notifications"), 7)
        self.assertEqual(self.inbox(self.exec, 'category=SUMMARY')['total'], 0)
        # other people are not affected, and switching back shows everything again
        self.note(self.manager_id, 'Manager due', 'WARNING', 'DUE_DATE')
        self.assertEqual(self.titles(self.manager), ['Manager due'])
        self.exec.put('/api/notifications/preferences', json={'preferences': {'DEADLINE': True, 'SUMMARY': True}})
        self.assertEqual(self.inbox(self.exec)['total'], 7)
        # invalid requests
        for body in ({}, {'preferences': {}}, {'preferences': {'NOPE': True}}, {'preferences': {'DEADLINE': 'no'}},
                     {'preferences': ['DEADLINE']}, {'preferences': {'DEADLINE': 0}}, []):
            self.assertEqual(self.exec.put('/api/notifications/preferences', json=body).status_code, 400, body)
        self.assertEqual(self.inbox(self.exec)['total'], 7)
        self.assertEqual(self.anonymous().get('/api/notifications/preferences').status_code, 401)

    def test_09_clearing_does_not_touch_hidden_categories(self):
        ids = self.seed_exec_inbox()
        self.exec.patch(f"/api/notifications/{ids['summary']}/read")
        self.exec.put('/api/notifications/preferences', json={'preferences': {'SUMMARY': False}})
        self.assertEqual(self.exec.post('/api/notifications/clear-read').json['cleared'], 0)   # the read one is hidden, not cleared
        self.exec.put('/api/notifications/preferences', json={'preferences': {'SUMMARY': True}})
        self.assertEqual(self.inbox(self.exec)['total'], 7)

    def test_10_the_reminder_check_still_creates_categorised_notifications(self):
        self.execute("DELETE FROM notifications")
        self.execute("UPDATE approvals SET current_status = 'Documents Pending', official_deadline = ? WHERE id = ?",
                     (iso(7), EXEC_APPROVAL))
        res = self.admin.post('/api/notifications/run-check')
        self.assertEqual(res.status_code, 200)
        self.assertGreater(res.json['created'], 0)
        categories = {n['category'] for client in (self.admin, self.manager, self.exec)
                      for n in self.inbox(client, 'limit=200')['notifications']}
        self.assertTrue(categories <= {'DEADLINE', 'RENEWAL', 'WORKFLOW', 'SUMMARY', 'ACCOUNT'})
        self.assertIn('DEADLINE', categories)
        for client in (self.admin, self.manager, self.exec):
            data = self.inbox(client, 'limit=200')
            self.assertEqual(data['unread_count'], sum(data['unread_by_category'].values()))
            self.assertEqual(data['unread_count'], self.inbox(client, 'filter=unread&limit=200')['total'])
        self.assertEqual(self.exec.post('/api/notifications/run-check').status_code, 403)

    def test_11_workflow_notifications_are_in_the_workflow_category(self):
        self.execute("DELETE FROM notifications")
        res = self.manager.patch(f'/api/approvals/{EXEC_APPROVAL}/assign', json={'assigned_to_id': self.manager_id})
        self.assertEqual(res.status_code, 200)
        res = self.manager.patch(f'/api/approvals/{EXEC_APPROVAL}/assign', json={'assigned_to_id': EXEC_ID})
        self.assertEqual(res.status_code, 200)
        mine = self.inbox(self.exec, 'category=WORKFLOW')
        self.assertGreaterEqual(mine['total'], 1)


# ============================================================================
# DASHBOARD
# ============================================================================
class TestDashboard(ImprovementCase):
    def stats(self, client=None):
        res = (client or self.admin).get('/api/stats')
        self.assertEqual(res.status_code, 200)
        return res.json

    OPEN = "('Draft','Documents Pending','Ready for Submission','Submitted','Under Review','Clarification Required')"
    UNFILED = "('Draft','Documents Pending','Ready for Submission')"

    def unfile_exec_approval(self):
        """Deadline figures only count applications not yet filed."""
        self.execute("UPDATE approvals SET current_status = 'Documents Pending' WHERE id = ?", (EXEC_APPROVAL,))

    def test_01_existing_figures_are_unchanged_and_new_ones_added(self):
        data = self.stats()
        for key in ('kpis', 'status_distribution', 'authority_stats', 'project_stats'):
            self.assertIn(key, data)
        for key in ('total_approvals', 'pending_approvals', 'overdue_approvals', 'total_projects'):
            self.assertIn(key, data['kpis'])
        for key in ('critical_approvals', 'escalated_approvals', 'expedited_approvals', 'pending_expedite_requests',
                    'active_renewals', 'unassigned_open', 'expired_approvals'):
            self.assertIn(key, data['kpis'])
        for key in ('priority_distribution', 'deadline_buckets', 'waiting_at_authority', 'workload', 'monthly_trend', 'my_work'):
            self.assertIn(key, data)

    def test_02_extra_kpis_match_the_data(self):
        self.maintain()
        k = self.stats()['kpis']
        self.assertEqual(k['critical_approvals'], self.count(f"SELECT COUNT(*) FROM approvals WHERE priority = 'Critical' AND current_status IN {self.OPEN}"))
        self.assertEqual(k['expired_approvals'], self.count("SELECT COUNT(*) FROM approvals WHERE current_status = 'Expired'"))
        self.assertEqual(k['unassigned_open'], self.count(f"SELECT COUNT(*) FROM approvals WHERE assigned_to_id IS NULL AND current_status IN {self.OPEN}"))
        self.assertEqual(k['escalated_approvals'], self.count(f"SELECT COUNT(*) FROM approvals WHERE priority_reason IS NOT NULL AND current_status IN {self.OPEN}"))
        self.assertGreaterEqual(k['critical_approvals'], 1)              # approval 13 escalates to Critical
        before = k['pending_expedite_requests']
        self.assertEqual(self.exec.post(f'/api/approvals/{EXEC_APPROVAL}/expedite', json={'reason': 'Hearing next week'}).status_code, 201)
        self.assertEqual(self.stats()['kpis']['pending_expedite_requests'], before + 1)
        before = self.stats()['kpis']['active_renewals']
        self.assertEqual(self.exec.post('/api/approvals/7/renewals', json={}).status_code, 201)
        self.assertEqual(self.stats()['kpis']['active_renewals'], before + 1)

    def test_03_priority_distribution_adds_up_to_the_open_approvals(self):
        data = self.stats()
        self.assertEqual(set(data['priority_distribution']), {'Critical', 'High', 'Medium', 'Low'})
        self.assertEqual(sum(data['priority_distribution'].values()), self.count(f"SELECT COUNT(*) FROM approvals WHERE current_status IN {self.OPEN}"))
        self.execute("UPDATE approvals SET priority = 'Low' WHERE id = ?", (EXEC_APPROVAL,))
        low = self.stats()['priority_distribution']['Low']
        self.execute("UPDATE approvals SET priority = 'High' WHERE id = ?", (EXEC_APPROVAL,))
        self.assertEqual(self.stats()['priority_distribution']['Low'], low - 1)

    def test_04_deadline_buckets(self):
        self.unfile_exec_approval()
        data = self.stats()['deadline_buckets']
        self.assertEqual(sum(data.values()), self.count(f"SELECT COUNT(*) FROM approvals WHERE current_status IN {self.UNFILED}"))
        self.execute("UPDATE approvals SET current_status = 'Submitted' WHERE id = ?", (EXEC_APPROVAL,))
        self.assertEqual(sum(self.stats()['deadline_buckets'].values()), sum(data.values()) - 1)
        self.unfile_exec_approval()
        self.execute("UPDATE approvals SET official_deadline = ? WHERE id = ?", (iso(400), EXEC_APPROVAL))
        self.base = self.stats()['deadline_buckets']
        self.assertEqual(self.base['later'] >= 1, True)
        expectations = {-1: 'overdue', 0: 'within_7', 7: 'within_7', 8: 'within_15', 15: 'within_15', 16: 'within_30',
                        30: 'within_30', 31: 'later'}
        for days, name in expectations.items():
            self.execute("UPDATE approvals SET official_deadline = ? WHERE id = ?", (iso(days), EXEC_APPROVAL))
            now = self.stats()['deadline_buckets']
            self.assertEqual(sum(now.values()), sum(self.base.values()))
            gained = [k for k in now if now[k] > self.base[k]]
            if name == 'later':
                self.assertEqual(now, self.base, f'{days} days')
            else:
                self.assertEqual(gained, [name], f'{days} days')
        # missing and malformed dates are counted as "no date" and never raise
        self.execute("UPDATE approvals SET official_deadline = NULL WHERE id = ?", (EXEC_APPROVAL,))
        self.assertEqual(self.stats()['deadline_buckets']['no_date'], self.base['no_date'] + 1)
        self.execute("UPDATE approvals SET official_deadline = 'soon-ish' WHERE id = ?", (EXEC_APPROVAL,))
        self.assertEqual(self.stats()['deadline_buckets']['no_date'], self.base['no_date'] + 1)
        self.execute("UPDATE approvals SET official_deadline = '' WHERE id = ?", (EXEC_APPROVAL,))
        self.assertEqual(self.stats()['deadline_buckets']['no_date'], self.base['no_date'] + 1)

    def test_05_waiting_at_authority_ageing(self):
        self.execute("UPDATE approvals SET submission_date = ? WHERE id = 8", (iso(-5),))
        base = self.stats()['waiting_at_authority']
        self.assertGreaterEqual(base['d0_15'], 1)
        for days, key in ((-20, 'd16_30'), (-45, 'd31_60'), (-90, 'd60_plus')):
            self.execute("UPDATE approvals SET submission_date = ? WHERE id = 8", (iso(days),))
            now = self.stats()['waiting_at_authority']
            self.assertEqual(now[key], base[key] + 1, key)
            self.assertEqual(now['d0_15'], base['d0_15'] - 1)
        self.execute("UPDATE approvals SET submission_date = 'garbage' WHERE id = 8")
        self.assertEqual(self.stats()['waiting_at_authority']['no_date'], base['no_date'] + 1)
        total = sum(self.stats()['waiting_at_authority'].values())
        self.assertEqual(total, self.count("SELECT COUNT(*) FROM approvals WHERE current_status IN ('Submitted','Under Review','Clarification Required')"))

    def test_06_workload_per_active_assignee(self):
        data = self.stats()['workload']
        by_id = {w['id']: w for w in data}
        self.assertTrue(data)
        self.assertEqual(sum(w['open_count'] for w in data),
                         self.count(f"SELECT COUNT(*) FROM approvals WHERE assigned_to_id IS NOT NULL AND current_status IN {self.OPEN}"))
        self.assertEqual(by_id[EXEC_ID]['open_count'], self.count(f"SELECT COUNT(*) FROM approvals WHERE assigned_to_id = ? AND current_status IN {self.OPEN}", (EXEC_ID,)))
        self.assertEqual([w['open_count'] for w in data], sorted((w['open_count'] for w in data), reverse=True))
        self.assertTrue(all(w['overdue_count'] >= 0 and w['critical_count'] >= 0 for w in data))
        self.unfile_exec_approval()
        self.execute("UPDATE approvals SET official_deadline = ? WHERE id = ?", (iso(30), EXEC_APPROVAL))
        quiet = {w['id']: w for w in self.stats()['workload']}[EXEC_ID]['overdue_count']
        self.execute("UPDATE approvals SET official_deadline = ? WHERE id = ?", (iso(-3), EXEC_APPROVAL))
        self.assertEqual({w['id']: w for w in self.stats()['workload']}[EXEC_ID]['overdue_count'], quiet + 1)
        # a deactivated person disappears from the workload
        self.assertEqual(self.admin.post(f'/api/users/{EXEC_ID}/deactivate', json={'unassign': True}).status_code, 200)
        self.assertNotIn(EXEC_ID, {w['id'] for w in self.stats()['workload']})

    def test_07_monthly_trend(self):
        trend = self.stats()['monthly_trend']
        self.assertEqual([t['month'] for t in trend], ['2026-06', '2026-07', '2026-08', '2026-09', '2026-10', '2026-11'])
        self.assertTrue(all(isinstance(t['registered'], int) and isinstance(t['approved'], int) for t in trend))
        before = trend[-1]
        res = self.manager.post('/api/approvals', json={'project_id': 1, 'authority_id': 1, 'approval_type': 'Trend NOC'})
        self.assertEqual(res.status_code, 201)
        self.execute("UPDATE activity_logs SET created_at = '2026-11-10 09:00:00' WHERE approval_id = ?", (res.json['id'],))
        self.assertEqual(self.stats()['monthly_trend'][-1]['registered'], before['registered'] + 1)

    def test_08_my_work_is_about_the_signed_in_person(self):
        mine = self.stats(self.exec)['my_work']
        self.assertEqual(mine['role'], 'Legal Executive')
        self.assertEqual(mine['open'], self.count(f"SELECT COUNT(*) FROM approvals WHERE assigned_to_id = ? AND current_status IN {self.OPEN}", (EXEC_ID,)))
        self.assertGreaterEqual(mine['open'], mine['overdue'] + 0)
        self.unfile_exec_approval()
        self.execute("UPDATE approvals SET official_deadline = ? WHERE id = ?", (iso(3), EXEC_APPROVAL))
        due = self.stats(self.exec)['my_work']['due_7']
        self.execute("UPDATE approvals SET official_deadline = ? WHERE id = ?", (iso(20), EXEC_APPROVAL))
        self.assertEqual(self.stats(self.exec)['my_work']['due_7'], due - 1)
        before = self.stats(self.exec)['my_work']['my_pending_expedites']
        self.exec.post(f'/api/approvals/{EXEC_APPROVAL}/expedite', json={'reason': 'Needed quickly'})
        self.assertEqual(self.stats(self.exec)['my_work']['my_pending_expedites'], before + 1)
        self.assertEqual(self.stats(self.manager)['my_work']['my_pending_expedites'], 0)

    def test_09_every_role_can_open_the_dashboard_and_nothing_is_changed(self):
        before = self.snapshot()
        for client in (self.admin, self.manager, self.exec):
            self.assertEqual(client.get('/api/stats').status_code, 200)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.anonymous().get('/api/stats').status_code, 401)

    def test_10_executive_dashboard_is_scoped_to_assigned_approvals_and_location(self):
        """Legal Executives must not see org-wide insight figures or team workload."""
        admin = self.stats(self.admin)
        exec_data = self.stats(self.exec)
        self.assertEqual(exec_data['insights_scope'], 'assigned_location')
        self.assertEqual(admin['insights_scope'], 'organisation')
        self.assertEqual(exec_data['workload'], [])
        self.assertTrue(exec_data['my_work']['scoped'])
        self.assertTrue(exec_data['my_work']['personal_trend'])

        # Priority / deadline / waiting counts cannot exceed the executive's assigned open set.
        open_mine = exec_data['my_work']['open']
        self.assertEqual(sum(exec_data['priority_distribution'].values()), open_mine)
        self.assertEqual(sum(exec_data['deadline_buckets'].values()),
                         self.count(f"SELECT COUNT(*) FROM approvals WHERE assigned_to_id = ? AND current_status IN {self.UNFILED}", (EXEC_ID,)))
        self.assertLessEqual(sum(exec_data['deadline_buckets'].values()), open_mine)
        self.assertLessEqual(sum(exec_data['waiting_at_authority'].values()), open_mine)
        # Org-wide admin totals stay larger (or equal only if the exec owns every open approval).
        self.assertGreaterEqual(sum(admin['priority_distribution'].values()), open_mine)

        # Personal six-month trend: an approval registered by someone else must not inflate the exec chart.
        before = exec_data['monthly_trend'][-1]['registered']
        res = self.manager.post('/api/approvals', json={
            'project_id': 1, 'authority_id': 1, 'approval_type': 'Exec Scope NOC',
            'assigned_to_id': EXEC_ID,
        })
        self.assertEqual(res.status_code, 201)
        self.execute("UPDATE activity_logs SET created_at = '2026-11-10 09:00:00' WHERE approval_id = ?", (res.json['id'],))
        # Created by the manager — executive personal trend must not rise.
        self.assertEqual(self.stats(self.exec)['monthly_trend'][-1]['registered'], before)
        # Admin org trend does rise.
        self.assertEqual(self.stats(self.admin)['monthly_trend'][-1]['registered'],
                         admin['monthly_trend'][-1]['registered'] + 1)

    def test_11_executive_attention_activity_and_no_project_progress(self):
        """Immediate Attention / Recent Activity are assigned+location; project progress is withheld."""
        admin = self.stats(self.admin)
        exec_data = self.stats(self.exec)
        self.assertFalse(exec_data.get('can_view_project_progress'))
        self.assertTrue(admin.get('can_view_project_progress'))
        self.assertEqual(exec_data['project_stats'], [])
        self.assertGreater(len(admin['project_stats']), 0)

        # Immediate attention for an executive is a subset of their assigned approvals.
        mine_ids = {r['id'] for r in self.rows(
            "SELECT id FROM approvals WHERE assigned_to_id = ?", (EXEC_ID,))}
        for item in exec_data['immediate_attention']:
            self.assertIn(item['id'], mine_ids)

        # Activity on someone else's approval must not appear in the executive feed.
        other = self.one(
            "SELECT id FROM approvals WHERE assigned_to_id IS NOT NULL AND assigned_to_id != ? LIMIT 1",
            (EXEC_ID,))
        self.assertIsNotNone(other)
        self.execute(
            "INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, created_at) "
            "SELECT ?, project_id, 'Other Person', 'Legal Manager', 'STATUS_CHANGE', 'Hidden from exec', "
            "'2099-01-01 12:00:00' FROM approvals WHERE id = ?",
            (other['id'], other['id']))
        feed = self.stats(self.exec)['recent_activities']
        self.assertTrue(all(a.get('approval_id') != other['id'] for a in feed))
        # Admin still sees the newest org-wide entry.
        admin_feed = self.stats(self.admin)['recent_activities']
        self.assertTrue(any(a.get('approval_id') == other['id'] for a in admin_feed))

        # Project creation remains blocked for executives at the API.
        self.assertEqual(self.exec.post('/api/projects', json={
            'code': 'EXEC-BLOCK', 'name': 'Should Fail', 'location': 'Hyderabad',
            'project_manager': 'Nobody', 'status': 'Planning',
        }).status_code, 403)


# ============================================================================
# REPORTS
# ============================================================================
class TestReports(ImprovementCase):
    def summary(self, query='', client=None):
        res = (client or self.admin).get('/api/reports/summary' + (('?' + query) if query else ''))
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        return res.json

    def csv_rows(self, query, client=None):
        res = (client or self.admin).get('/api/reports/export-csv?' + query)
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertIn('text/csv', res.headers['Content-Type'])
        return list(csv.reader(io.StringIO(res.get_data(as_text=True))))

    def test_01_unfiltered_summary_has_every_report(self):
        data = self.summary()
        for key in ('project_report', 'authority_report', 'pending_overdue_report', 'employee_report', 'renewals_report',
                    'completion_history_report', 'priority_report', 'expedite_report', 'renewal_cycles_report'):
            self.assertIn(key, data)
        self.assertEqual(data['filters'], {})
        self.assertEqual(len(data['project_report']), self.count("SELECT COUNT(*) FROM projects"))
        self.assertEqual(len(data['pending_overdue_report']),
                         self.count("SELECT COUNT(*) FROM approvals WHERE current_status IN "
                                    "('Draft','Documents Pending','Ready for Submission','Submitted','Under Review','Clarification Required')"))
        self.assertEqual(len(data['priority_report']), len(data['pending_overdue_report']))

    def test_02_filters_narrow_every_report(self):
        data = self.summary('project_id=1')
        self.assertEqual(data['filters'], {'project_id': 1})
        self.assertEqual([p['id'] for p in data['project_report']], [1])
        self.assertEqual(data['project_report'][0]['total_approvals'], self.count("SELECT COUNT(*) FROM approvals WHERE project_id = 1"))
        in_project = {r['id'] for r in self.rows("SELECT id FROM approvals WHERE project_id = 1")}
        for key in ('pending_overdue_report', 'renewals_report', 'completion_history_report', 'priority_report'):
            self.assertTrue({r['id'] for r in data[key]} <= in_project, key)
        self.assertEqual(sum(a['total_approvals'] for a in data['authority_report']), len(in_project))
        self.assertEqual(sum(e['total_assigned'] for e in data['employee_report']),
                         self.count("SELECT COUNT(*) FROM approvals WHERE project_id = 1 AND assigned_to_id IS NOT NULL"))
        data = self.summary(f'assigned_to_id={EXEC_ID}')
        self.assertEqual([e['id'] for e in data['employee_report']], [EXEC_ID])
        self.assertTrue(all(r['assigned_to_name'] == EXEC_NAME for r in data['pending_overdue_report']))
        data = self.summary('status=Approved')
        self.assertEqual(len(data['completion_history_report']), self.count("SELECT COUNT(*) FROM approvals WHERE current_status = 'Approved'"))
        self.assertEqual(data['pending_overdue_report'], [])
        data = self.summary('priority=Critical&status=Under Review')
        self.assertTrue(all(r['priority'] == 'Critical' and r['current_status'] == 'Under Review' for r in data['priority_report']))
        data = self.summary('authority_id=1')
        self.assertEqual([a['id'] for a in data['authority_report']], [1])
        none = self.summary('project_id=999999')
        self.assertEqual(none['project_report'], [])
        self.assertEqual(none['pending_overdue_report'], [])
        self.assertEqual(none['priority_report'], [])
        combined = self.summary(f'project_id=1&assigned_to_id={EXEC_ID}&status=Under Review')
        self.assertTrue(all(r['assigned_to_name'] == EXEC_NAME for r in combined['pending_overdue_report']))

    def test_03_bad_filters_are_a_clear_400(self):
        for query in ('project_id=abc', 'authority_id=1.5', 'assigned_to_id=x', 'status=Nope', 'priority=Extreme'):
            res = self.admin.get('/api/reports/summary?' + query)
            self.assertEqual(res.status_code, 400, query)
            self.assertIn('error', res.json)
            self.assertEqual(self.admin.get('/api/reports/export-csv?type=all_approvals&' + query).status_code, 400, query)

    def test_04_priority_report_shows_escalation(self):
        self.maintain()
        data = self.summary()['priority_report']
        order = {'Critical': 0, 'High': 1, 'Medium': 2, 'Low': 3}
        self.assertEqual([order[r['priority']] for r in data], sorted(order[r['priority']] for r in data))
        row = next(r for r in data if r['id'] == 13)
        self.assertEqual(row['priority'], 'Critical')
        self.assertTrue(row['escalated'])
        self.assertEqual(row['base_priority'], 'High')
        self.assertEqual(row['days_to_deadline'], 4)
        self.execute("UPDATE approvals SET official_deadline = 'bad' WHERE id = 13")
        self.assertIsNone(next(r for r in self.summary()['priority_report'] if r['id'] == 13)['days_to_deadline'])

    def test_05_expedite_and_renewal_cycle_reports(self):
        self.assertEqual(self.summary()['expedite_report'], [])
        self.assertEqual(self.summary()['renewal_cycles_report'], [])
        asked = self.exec.post(f'/api/approvals/{EXEC_APPROVAL}/expedite', json={'reason': 'Hearing next week'})
        self.assertEqual(asked.status_code, 201)
        started = self.exec.post('/api/approvals/7/renewals', json={})
        self.assertEqual(started.status_code, 201)
        expedite = self.summary()['expedite_report']
        self.assertEqual(len(expedite), 1)
        self.assertEqual((expedite[0]['status'], expedite[0]['requested_by_name'], expedite[0]['approval_id']),
                         ('Pending', EXEC_NAME, EXEC_APPROVAL))
        self.assertIsNone(expedite[0]['days_to_decide'])
        self.assertEqual(self.manager.patch(f"/api/expedite-requests/{asked.json['id']}", json={'action': 'approve', 'remarks': 'ok'}).status_code, 200)
        decided = self.summary()['expedite_report'][0]
        self.assertEqual((decided['status'], decided['decided_by_name']), ('Approved', 'Pooja Nambiar'))
        self.assertIsNotNone(decided['days_to_decide'])
        cycles = self.summary()['renewal_cycles_report']
        self.assertEqual([(c['approval_id'], c['cycle_number']) for c in cycles], [(7, 1)])
        # filters apply to them too
        self.assertEqual(self.summary('project_id=999999')['expedite_report'], [])
        self.assertEqual(self.summary(f"project_id={self.row(7)['project_id']}")['renewal_cycles_report'][0]['approval_id'], 7)
        self.assertEqual(self.summary(f'assigned_to_id={self.user_id("legal_manager")}')['renewal_cycles_report'], [])

    def test_06_every_csv_type_works_and_honours_the_filters(self):
        for report in ('all_approvals', 'project_status', 'authority_status', 'pending_overdue', 'employee_assigned',
                       'upcoming_renewals', 'priority_escalation', 'expedite_requests', 'renewal_cycles'):
            rows = self.csv_rows(f'type={report}')
            self.assertGreaterEqual(len(rows), 1, report)
            width = len(rows[0])
            self.assertTrue(all(len(r) == width for r in rows), report)
            filtered = self.csv_rows(f'type={report}&project_id=999999')
            self.assertLessEqual(len(filtered), len(rows), report)
        self.assertEqual(len(self.csv_rows('type=all_approvals')) - 1, self.count("SELECT COUNT(*) FROM approvals"))
        self.assertEqual(len(self.csv_rows('type=all_approvals&project_id=1')) - 1, self.count("SELECT COUNT(*) FROM approvals WHERE project_id = 1"))
        self.assertEqual(len(self.csv_rows('type=all_approvals&priority=Low&status=Draft')) - 1,
                         self.count("SELECT COUNT(*) FROM approvals WHERE priority = 'Low' AND current_status = 'Draft'"))
        self.assertEqual(len(self.csv_rows(f'type=pending_overdue&assigned_to_id={EXEC_ID}')) - 1,
                         len(self.summary(f'assigned_to_id={EXEC_ID}')['pending_overdue_report']))
        self.assertEqual(len(self.csv_rows('type=project_status&project_id=1')), 2)
        self.assertEqual(len(self.csv_rows('type=authority_status&authority_id=1')), 2)
        self.assertEqual(len(self.csv_rows(f'type=employee_assigned&assigned_to_id={EXEC_ID}')), 2)
        self.assertEqual(len(self.csv_rows('type=upcoming_renewals')) - 1, len(self.summary()['renewals_report']))
        self.assertEqual(len(self.csv_rows('type=priority_escalation')) - 1, len(self.summary()['priority_report']))
        # no type means the master list, as before
        self.assertEqual(len(self.csv_rows('')) - 1, self.count("SELECT COUNT(*) FROM approvals"))

    def test_07_an_unknown_report_type_is_refused(self):
        res = self.admin.get('/api/reports/export-csv?type=secrets')
        self.assertEqual(res.status_code, 400)
        self.assertIn('Unknown report type', res.json['error'])
        self.assertEqual(self.audit_count("action_type = 'REPORT_EXPORTED'"), 0)

    def test_08_csv_cannot_carry_spreadsheet_formulas(self):
        self.execute("UPDATE approvals SET remarks = ?, approval_type = ? WHERE id = ?", ('=1+1', '+SUM(A1)', EXEC_APPROVAL))
        self.execute("UPDATE approvals SET assigned_to_name = ? WHERE id = ?", ('@evil', 8))
        for report in ('all_approvals', 'pending_overdue', 'priority_escalation'):
            text = self.admin.get(f'/api/reports/export-csv?type={report}').get_data(as_text=True)
            for row in csv.reader(io.StringIO(text)):
                for cell in row:
                    self.assertFalse(cell[:1] in ('=', '+', '@') or cell[:1] == '\t', f'{report}: {cell!r}')
        text = self.admin.get('/api/reports/export-csv?type=all_approvals').get_data(as_text=True)
        self.assertIn("'=1+1", text)
        self.assertIn("'+SUM(A1)", text)
        # ordinary values are left alone, including negative numbers and dates
        self.assertIn('2026-', text)

    def test_09_exports_are_audited_with_the_filters(self):
        self.csv_rows('type=priority_escalation&project_id=1&priority=High')
        events = self.audit_rows("action_type = 'REPORT_EXPORTED'")
        self.assertEqual(len(events), 1)
        self.assertEqual((events[0]['category'], events[0]['entity_label'], events[0]['actor_name']),
                         ('REPORT', 'priority_escalation', 'Vikramaditya Sharma'))
        self.assertIn('project_id=1', events[0]['summary'])
        self.assertIn('priority=High', events[0]['summary'])
        self.csv_rows('type=all_approvals', client=self.manager)
        self.assertEqual(self.audit_rows("action_type = 'REPORT_EXPORTED'")[-1]['actor_role'], 'Legal Manager')
        # the audit page shows it to the manager too (business history)
        self.assertGreaterEqual(self.manager.get('/api/audit?category=REPORT').json['total'], 2)

    def test_10_report_access_by_role(self):
        for client in (self.admin, self.manager):
            self.assertEqual(client.get('/api/reports/summary').status_code, 200)
            self.assertEqual(client.get('/api/reports/export-csv?type=all_approvals').status_code, 200)
        self.assertEqual(self.exec.get('/api/reports/summary').status_code, 403)
        self.assertEqual(self.exec.get('/api/reports/export-csv?type=all_approvals').status_code, 403)
        self.assertEqual(self.anonymous().get('/api/reports/summary').status_code, 401)
        self.assertEqual(self.anonymous().get('/api/reports/export-csv').status_code, 401)
        self.assertEqual(self.audit_count("action_type = 'REPORT_EXPORTED'"), 2)


# ============================================================================
# THE EARLIER PHASES STILL BEHAVE
# ============================================================================
class TestEarlierBehaviourPreserved(ImprovementCase):
    def test_01_status_workflow_is_audited_and_still_works(self):
        # Approval 17 is Draft; Ready needs a document, so attach one then advance.
        self.assertEqual(vs.post_document(self.manager, vs.make_pdf(), 'audit.pdf', title='Gate', approval_id=17).status_code, 201)
        res = self.move(self.manager, 17, 'Ready for Submission')
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        self.assertGreaterEqual(self.audit_count("approval_id = 17 AND action_type = 'STATUS_CHANGE'"), 1)
        self.assertEqual(self.row(17)['current_status'], 'Ready for Submission')

    def test_02_login_session_and_roles_unchanged(self):
        for user in ('admin', 'legal_manager', 'legal_exec'):
            client, res = self.signin(user, PASSWORDS[user])
            self.assertEqual(res.status_code, 200, user)
            self.assertFalse(res.json['user']['must_change_password'])
            self.assertEqual(client.get('/api/auth/me').json['authenticated'], True)
            self.assertIn(res.json['user']['role'], ('Legal Manager', 'Legal Executive'))
        self.assertEqual(self.exec.patch('/api/approvals/2/status', json={'new_status': 'Approved'}).status_code, 403)

    def test_03_the_original_database_is_never_in_play(self):
        self.assertIn(os.path.normcase(os.path.abspath(vs._TEMP_DIR)), os.path.normcase(os.path.abspath(vs._TEMP_DB)))
        self.assertNotIn('OneDrive', vs._TEMP_DB)


if __name__ == '__main__':
    unittest.main(verbosity=2)
