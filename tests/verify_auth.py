"""
Tests for login, sessions and role-based permissions.

Isolated exactly like verify_system.py: importing it creates a temporary directory and points
CSCD_DATABASE_PATH / CSCD_UPLOAD_FOLDER into it before the application is imported. Every test
starts from a freshly seeded temporary database with throwaway passwords, and the directory is
deleted afterwards. The original database and the development database are never opened.

Run:  python verify_auth.py
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import atexit
import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone

import verify_system as vs
from werkzeug.security import check_password_hash

import auth
from database import init_db, legacy_db_path
from dev_accounts import DEV_ACCOUNTS, ensure_dev_accounts
from seed import populate_sample_data

app = vs.app
# Several test classes share the one temporary directory, so it is removed once, at exit.
atexit.register(shutil.rmtree, vs._TEMP_DIR, ignore_errors=True)
PASSWORDS = vs.TEST_PASSWORDS
_TEMPLATE_DB = os.path.join(vs._TEMP_DIR, 'template.db')
ALL_ROLES = ('admin', 'legal_manager', 'legal_exec')
ROLE_OF = {'admin': 'Legal Manager', 'legal_manager': 'Legal Manager', 'legal_exec': 'Legal Executive'}
EXEC_ID = 3          # sample employee "Kiran Kumar Reddy", attached to legal_exec
EXEC_NAME = 'Kiran Kumar Reddy'
_TIME = '%Y-%m-%d %H:%M:%S'


def _db():
    conn = sqlite3.connect(vs._TEMP_DB)
    conn.row_factory = sqlite3.Row
    return conn


def _ago(**kwargs):
    return (datetime.now(timezone.utc) - timedelta(**kwargs)).strftime(_TIME)


class AuthTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        vs.TestLegalApprovalManagementSystem.setUpClass()   # refuses anything but the temp database

    def setUp(self):
        # Password hashing is deliberately slow, so the seeded database with its accounts is built
        # once and copied for every test (each test still starts from identical, fresh data).
        if not os.path.exists(_TEMPLATE_DB):
            populate_sample_data(_TEMPLATE_DB, vs._TEMP_UPLOADS)
            ensure_dev_accounts(_TEMPLATE_DB, passwords=PASSWORDS)
        for suffix in ('', '-journal', '-wal', '-shm'):
            try:
                os.remove(vs._TEMP_DB + suffix)
            except FileNotFoundError:
                pass
        shutil.copyfile(_TEMPLATE_DB, vs._TEMP_DB)

    def anonymous(self):
        return app.test_client()

    def as_user(self, username):
        return vs.login_client(app.test_client(), username)

    def one(self, sql, params=()):
        conn = _db()
        try:
            return conn.execute(sql, params).fetchone()
        finally:
            conn.close()

    def execute(self, sql, params=()):
        conn = _db()
        conn.execute(sql, params)
        conn.commit()
        conn.close()


class TestAuthentication(AuthTestCase):
    # -- every route is protected -------------------------------------------------
    @staticmethod
    def _api_routes():
        for rule in app.url_map.iter_rules():
            # Public auth endpoints are exempt; change-password and onboarding need a login and a rule.
            if rule.rule.startswith('/api/') and rule.endpoint not in (
                    'auth.login', 'auth.me', 'auth.logout',
                    'auth.register', 'auth.verify_email', 'auth.resend_verification'):
                for method in sorted(rule.methods - {'HEAD', 'OPTIONS'}):
                    yield rule, method, re.sub(r'<[^>]+>', '1', rule.rule)

    def test_01_every_api_route_requires_login(self):
        client = self.anonymous()
        checked = 0
        for rule, method, url in self._api_routes():
            res = client.open(url, method=method, json={})
            self.assertEqual(res.status_code, 401, f'{method} {url} answered {res.status_code} without a login')
            res.close()
            checked += 1
        self.assertGreater(checked, 25)

    def test_02_every_api_route_has_an_access_rule_and_no_rule_is_stale(self):
        seen = set()
        for rule, method, url in self._api_routes():
            seen.add((rule.endpoint, method))
            self.assertIn((rule.endpoint, method), auth.ACCESS_RULES, f'No access rule for {method} {rule.endpoint}')
        self.assertEqual(set(auth.ACCESS_RULES) - seen, set(), 'ACCESS_RULES has entries for routes that do not exist')

    def test_03_page_shell_is_public_but_contains_no_data(self):
        client = self.anonymous()
        for url in ('/', '/login', '/static/js/app.js'):
            page = client.get(url)
            self.assertEqual(page.status_code, 200, url)
            if url.endswith('.js'):
                js = page.get_data(as_text=True)
            page.close()
        for secret in PASSWORDS.values():
            self.assertNotIn(secret, js)
        self.assertNotIn('personas', js)

    # -- login ----------------------------------------------------------------------
    def test_04_login_success_and_session_cookie(self):
        client = self.anonymous()
        res = client.post('/api/auth/login', json={'username': 'legal_exec', 'password': PASSWORDS['legal_exec']})
        self.assertEqual(res.status_code, 200)
        body = res.json
        self.assertEqual(body['user']['role'], 'Legal Executive')
        self.assertEqual(body['user']['id'], EXEC_ID)
        self.assertTrue(body['csrf_token'])
        cookie = next(c for c in res.headers.getlist('Set-Cookie') if c.startswith('cscd_session='))
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Lax', cookie)
        self.assertNotIn('Max-Age', cookie)       # browser-session cookie; the server enforces expiry
        me = client.get('/api/auth/me').json
        self.assertTrue(me['authenticated'])
        self.assertEqual(me['user']['username'], 'legal_exec')
        self.assertEqual(client.get('/api/stats').status_code, 200)

    def test_05_responses_never_contain_passwords_or_hashes(self):
        client = self.as_user('admin')
        texts = [
            client.post('/api/auth/login', json={'username': 'admin', 'password': PASSWORDS['admin']}).get_data(as_text=True),
            client.get('/api/auth/me').get_data(as_text=True),
            client.get('/api/users').get_data(as_text=True),
        ]
        for text in texts:
            # 'must_change_password' is a harmless boolean flag; any other mention of a password is a leak.
            self.assertNotIn('password', text.lower().replace('"password"', '').replace('must_change_password', ''))
            self.assertNotIn('scrypt:', text)
            self.assertNotIn('pbkdf2:', text)
            for secret in PASSWORDS.values():
                self.assertNotIn(secret, text)
        # A Legal Manager's directory shows account status (username, last sign-in, locked) for user
        # management, but never a hash or a raw failure counter. Legal Executives see none of it.
        for user in client.get('/api/users').json:
            for hidden in ('password_hash', 'failed_login_attempts', 'locked_until'):
                self.assertNotIn(hidden, user)
        for user in self.as_user('legal_manager').get('/api/users').json:
            for hidden in ('password_hash', 'failed_login_attempts', 'locked_until'):
                self.assertNotIn(hidden, user)
        for user in self.as_user('legal_exec').get('/api/users').json:
            for hidden in ('password_hash', 'username', 'failed_login_attempts', 'locked_until',
                           'last_login_at', 'must_change_password', 'has_login', 'locked'):
                self.assertNotIn(hidden, user, f'legal_exec can see {hidden}')

    def test_06_wrong_credentials_give_one_generic_message(self):
        client = self.anonymous()
        wrong_password = client.post('/api/auth/login', json={'username': 'legal_exec', 'password': 'not-the-password'})
        unknown_user = client.post('/api/auth/login', json={'username': 'nobody_here', 'password': 'not-the-password'})
        self.assertEqual(wrong_password.status_code, 401)
        self.assertEqual(unknown_user.status_code, 401)
        self.assertEqual(wrong_password.json['error'], 'Invalid username or password.')
        self.assertEqual(wrong_password.json, unknown_user.json)
        self.assertFalse(any(c.startswith('cscd_session=') for c in wrong_password.headers.getlist('Set-Cookie')))
        self.assertEqual(client.post('/api/auth/login', json={}).status_code, 400)
        self.assertEqual(client.post('/api/auth/login', json={'username': 'x', 'password': ''}).status_code, 400)
        self.assertEqual(client.post('/api/auth/login', json={'username': ['a'], 'password': {'b': 1}}).status_code, 400)

    def test_07_username_is_case_insensitive(self):
        res = self.anonymous().post('/api/auth/login', json={'username': '  Legal_EXEC ', 'password': PASSWORDS['legal_exec']})
        self.assertEqual(res.status_code, 200)

    def test_08_passwords_are_stored_hashed(self):
        conn = _db()
        rows = conn.execute("SELECT username, password_hash FROM users WHERE username IS NOT NULL").fetchall()
        conn.close()
        self.assertEqual({r['username'] for r in rows}, {a[0] for a in DEV_ACCOUNTS})
        for row in rows:
            plain = PASSWORDS[row['username']]
            self.assertNotEqual(row['password_hash'], plain)
            self.assertNotIn(plain, row['password_hash'])
            self.assertTrue(row['password_hash'].startswith(('scrypt:', 'pbkdf2:')))
            self.assertTrue(check_password_hash(row['password_hash'], plain))
        with open(vs._TEMP_DB, 'rb') as handle:     # nowhere in the database file either
            raw = handle.read()
        for plain in PASSWORDS.values():
            self.assertNotIn(plain.encode(), raw)

    def test_09_only_a_token_hash_is_stored_server_side(self):
        client = self.as_user('legal_manager')
        token = client.get_cookie('cscd_session').value
        row = self.one("SELECT token_hash FROM auth_sessions")
        self.assertEqual(row['token_hash'], hashlib.sha256(token.encode()).hexdigest())
        self.assertNotEqual(row['token_hash'], token)

    def test_10_logout_ends_the_server_session(self):
        client = self.as_user('legal_manager')
        stale = client.get_cookie('cscd_session').value
        self.assertEqual(client.post('/api/auth/logout').status_code, 200)
        self.assertEqual(client.get('/api/stats').status_code, 401)
        self.assertEqual(self.one("SELECT COUNT(*) AS n FROM auth_sessions")['n'], 0)
        # Replaying the old cookie does not resurrect the session.
        replay = self.anonymous()
        replay.set_cookie('cscd_session', stale)
        self.assertEqual(replay.get('/api/stats').status_code, 401)
        self.assertFalse(replay.get('/api/auth/me').json['authenticated'])

    def test_11_idle_and_absolute_session_expiry(self):
        client = self.as_user('legal_exec')
        self.assertEqual(client.get('/api/stats').status_code, 200)
        self.execute("UPDATE auth_sessions SET last_seen_at = ?", (_ago(minutes=int(auth.IDLE_TIMEOUT.total_seconds() // 60) + 1),))
        res = client.get('/api/stats')
        self.assertEqual(res.status_code, 401)
        self.assertIn('expired', res.json['error'])
        self.assertEqual(self.one("SELECT COUNT(*) AS n FROM auth_sessions")['n'], 0)

        client = self.as_user('legal_exec')
        self.execute("UPDATE auth_sessions SET expires_at = ?", (_ago(seconds=1),))
        self.assertEqual(client.get('/api/stats').status_code, 401)

    def test_12_deactivated_user_loses_access_immediately(self):
        client = self.as_user('legal_exec')
        self.assertEqual(client.get('/api/stats').status_code, 200)
        self.execute("UPDATE users SET active = 0 WHERE username = 'legal_exec'")
        self.assertEqual(client.get('/api/stats').status_code, 401)
        res = self.anonymous().post('/api/auth/login', json={'username': 'legal_exec', 'password': PASSWORDS['legal_exec']})
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json['error'], 'Invalid username or password.')

    def test_13_lockout_after_repeated_failures(self):
        client = self.anonymous()
        for _ in range(auth.MAX_FAILED_LOGINS):
            self.assertEqual(client.post('/api/auth/login', json={'username': 'legal_exec', 'password': 'wrong-wrong-1'}).status_code, 401)
        locked = client.post('/api/auth/login', json={'username': 'legal_exec', 'password': PASSWORDS['legal_exec']})
        self.assertEqual(locked.status_code, 429)          # even the correct password is refused while locked
        self.assertIn('Try again', locked.json['error'])
        # Other accounts are unaffected.
        self.assertEqual(self.anonymous().post('/api/auth/login', json={'username': 'legal_manager', 'password': PASSWORDS['legal_manager']}).status_code, 200)
        # Once the lock lapses the correct password works and the counter is cleared.
        self.execute("UPDATE users SET locked_until = ? WHERE username = 'legal_exec'", (_ago(seconds=1),))
        self.assertEqual(client.post('/api/auth/login', json={'username': 'legal_exec', 'password': PASSWORDS['legal_exec']}).status_code, 200)
        row = self.one("SELECT failed_login_attempts, locked_until FROM users WHERE username = 'legal_exec'")
        self.assertEqual((row['failed_login_attempts'], row['locked_until']), (0, None))

    def test_14_a_good_login_resets_earlier_failures(self):
        client = self.anonymous()
        for _ in range(auth.MAX_FAILED_LOGINS - 1):
            client.post('/api/auth/login', json={'username': 'legal_exec', 'password': 'wrong-wrong-1'})
        self.assertEqual(client.post('/api/auth/login', json={'username': 'legal_exec', 'password': PASSWORDS['legal_exec']}).status_code, 200)
        self.assertEqual(self.one("SELECT failed_login_attempts AS n FROM users WHERE username='legal_exec'")['n'], 0)

    # -- CSRF / origin -----------------------------------------------------------------
    def test_15_state_changing_requests_need_the_csrf_token(self):
        client = self.as_user('admin')
        payload = {'project_id': 1, 'authority_id': 1, 'approval_type': 'CSRF check'}
        token = client.environ_base.pop('HTTP_X_CSRF_TOKEN')
        self.assertEqual(client.post('/api/approvals', json=payload).status_code, 403)
        self.assertEqual(client.post('/api/approvals', json=payload, headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
        self.assertEqual(self.one("SELECT COUNT(*) AS n FROM approvals WHERE approval_type='CSRF check'")['n'], 0)
        self.assertEqual(client.post('/api/approvals', json=payload, headers={'X-CSRF-Token': token}).status_code, 201)
        # Reads do not need it.
        self.assertEqual(client.get('/api/stats').status_code, 200)

    def test_16_cross_origin_requests_are_rejected(self):
        client = self.as_user('admin')
        res = client.post('/api/approvals', json={'project_id': 1, 'authority_id': 1, 'approval_type': 'X'},
                          headers={'Origin': 'http://evil.example'})
        self.assertEqual(res.status_code, 403)
        login = self.anonymous().post('/api/auth/login', json={'username': 'admin', 'password': PASSWORDS['admin']},
                                      headers={'Origin': 'http://evil.example'})
        self.assertEqual(login.status_code, 403)
        same = self.anonymous().post('/api/auth/login', json={'username': 'admin', 'password': PASSWORDS['admin']},
                                     headers={'Origin': 'http://localhost'})
        self.assertEqual(same.status_code, 200)

    def test_17_security_headers(self):
        res = self.as_user('admin').get('/api/stats')
        self.assertEqual(res.headers['Cache-Control'], 'no-store')
        self.assertEqual(res.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(res.headers['X-Frame-Options'], 'SAMEORIGIN')

    # -- identity comes from the session ---------------------------------------------------
    def test_18_client_supplied_identity_is_ignored(self):
        client = self.as_user('legal_exec')
        res = client.post('/api/approvals', json={
            'project_id': 1, 'authority_id': 1, 'approval_type': 'Identity check',
            'created_by_user': 'Mallory', 'created_by_role': 'Legal Manager', 'assigned_by_name': 'Mallory'})
        self.assertEqual(res.status_code, 201)
        new_id = res.json['id']
        log = self.one("SELECT user_name, user_role FROM activity_logs WHERE approval_id=? AND action_type='RECORD_CREATED'", (new_id,))
        self.assertEqual((log['user_name'], log['user_role']), (EXEC_NAME, 'Legal Executive'))
        self.assertEqual(self.one("SELECT assigned_by_name AS n FROM approvals WHERE id=?", (new_id,))['n'], EXEC_NAME)

        res = vs.post_document(client, vs.make_pdf(), 'identity.pdf', title='Identity doc',
                               uploaded_by='Mallory', uploaded_by_role='Legal Manager')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(self.one("SELECT uploaded_by AS n FROM documents WHERE id=?", (res.json['id'],))['n'], EXEC_NAME)

        own = self.one("SELECT id FROM approvals WHERE assigned_to_id=? ORDER BY id", (EXEC_ID,))['id']
        client.patch(f'/api/approvals/{own}/status', json={'new_status': 'Under Review', 'remarks': 'r',
                                                            'user_name': 'Mallory', 'user_role': 'Legal Manager'})
        change = self.one("SELECT user_name, user_role FROM activity_logs WHERE approval_id=? AND action_type='STATUS_CHANGE' ORDER BY id DESC", (own,))
        self.assertEqual((change['user_name'], change['user_role']), (EXEC_NAME, 'Legal Executive'))


class TestRolePermissions(AuthTestCase):
    def setUp(self):
        super().setUp()
        conn = _db()
        self.own = conn.execute("SELECT id FROM approvals WHERE assigned_to_id = ? ORDER BY id", (EXEC_ID,)).fetchone()['id']
        # Someone else's approval that is still in progress (a closed approval can no longer be
        # moved through the workflow or signed off, which is not what these permission tests are about).
        self.other = conn.execute("""SELECT id FROM approvals
                                     WHERE (assigned_to_id IS NULL OR assigned_to_id <> ?)
                                       AND current_status NOT IN ('Approved', 'Rejected', 'Expired') ORDER BY id""",
                                  (EXEC_ID,)).fetchone()['id']
        self.foreign_doc = conn.execute("""
            SELECT d.id FROM documents d LEFT JOIN approvals a ON d.approval_id = a.id
            WHERE d.uploaded_by <> ? AND (a.assigned_to_id IS NULL OR a.assigned_to_id <> ?) ORDER BY d.id
        """, (EXEC_NAME, EXEC_ID)).fetchone()['id']
        conn.close()

    def _matrix(self):
        """(method, url, json, roles allowed). Denied roles must get 403; allowed roles must
        get anything except 401/403 (the route's own 200/201/400/404 is fine)."""
        managers = {'admin', 'legal_manager'}          # both are Legal Manager
        workers = managers | {'legal_exec'}
        everyone = set(ALL_ROLES)
        return [
            ('GET', '/api/stats', None, everyone),
            ('GET', '/api/projects', None, everyone),
            ('GET', '/api/projects/1', None, everyone),
            ('GET', '/api/approvals', None, everyone),
            ('GET', f'/api/approvals/{self.other}', None, everyone),
            ('GET', '/api/documents', None, everyone),
            ('GET', f'/api/documents/{self.foreign_doc}/preview', None, everyone),
            ('GET', f'/api/documents/{self.foreign_doc}/download', None, everyone),
            ('GET', '/api/deadlines', None, everyone),
            ('GET', '/api/users', None, everyone),
            ('GET', '/api/authorities', None, everyone),
            ('GET', '/api/notifications', None, everyone),
            ('POST', '/api/notifications/mark-all-read', {}, everyone),
            ('PATCH', '/api/notifications/999999/read', {}, everyone),
            ('GET', '/api/reports/summary', None, managers),
            ('GET', '/api/reports/export-csv?type=all_approvals', None, managers),
            ('POST', '/api/projects', 'project', managers),
            ('PUT', '/api/projects/1', {'description': 'edited'}, managers),
            ('DELETE', '/api/projects/999999', None, managers),
            ('POST', '/api/approvals', {'project_id': 1, 'authority_id': 1, 'approval_type': 'T'}, workers),
            ('PUT', f'/api/approvals/{self.own}', {'remarks': 'edit'}, workers),
            ('PATCH', f'/api/approvals/{self.own}/status', {'new_status': 'Under Review', 'remarks': 'r'}, workers),
            ('DELETE', '/api/approvals/999999', None, managers),
            ('PATCH', f'/api/approvals/{self.own}/assign', {'assigned_to_id': EXEC_ID}, managers),
            ('POST', f'/api/approvals/{self.own}/internal-review', {'internal_review_status': 'Pending Review'}, managers),
            ('POST', '/api/documents', {'project_id': 1, 'title': 'T'}, workers),
            ('PATCH', f'/api/documents/{self.foreign_doc}/verify', {'verification_status': 'Verified'}, managers),
            ('DELETE', '/api/documents/999999', None, workers),
            ('POST', '/api/deadlines/verify', {'approval_id': self.own, 'statutory_act_reference': 'Act',
                                               'verified_deadline_date': '2027-01-01'}, managers),
            ('POST', '/api/users', 'user', managers),
        ]

    def test_01_role_matrix(self):
        for username in ALL_ROLES:
            client = self.as_user(username)
            for method, url, body, allowed in self._matrix():
                if body == 'project':
                    body = {'code': f'T-{username}', 'name': f'Test {username}', 'location': 'X', 'project_manager': 'Y',
                            'start_date': '2026-01-01', 'status': 'Planning'}
                elif body == 'user':
                    body = {'name': 'New Person', 'email': f'{username}@example.test', 'role': 'Legal Executive'}
                res = client.open(url, method=method, json=body) if body is not None else client.open(url, method=method)
                if username in allowed:
                    self.assertNotIn(res.status_code, (401, 403), f'{username} should be allowed {method} {url}: {res.status_code} {res.get_data(as_text=True)[:150]}')
                else:
                    self.assertEqual(res.status_code, 403, f'{username} should be refused {method} {url}, got {res.status_code}')
                res.close()

    # -- Legal Executive: object-level rules ----------------------------------------------
    def test_02_executive_can_only_change_their_own_approvals(self):
        client = self.as_user('legal_exec')
        before = self.one("SELECT * FROM approvals WHERE id=?", (self.other,))
        self.assertEqual(client.put(f'/api/approvals/{self.other}', json={'remarks': 'hijack'}).status_code, 403)
        self.assertEqual(client.patch(f'/api/approvals/{self.other}/status', json={'new_status': 'Approved', 'remarks': 'x'}).status_code, 403)
        self.assertEqual(client.post('/api/deadlines/verify', json={
            'approval_id': self.other, 'statutory_act_reference': 'Act', 'verified_deadline_date': '2027-01-01'}).status_code, 403)
        self.assertEqual(client.post('/api/documents', json={'project_id': 1, 'title': 'T', 'approval_id': self.other}).status_code, 403)
        self.assertEqual(tuple(self.one("SELECT * FROM approvals WHERE id=?", (self.other,))), tuple(before))
        # ...but may read it, and may change their own. Regulatory date verification stays Legal Manager only.
        self.assertEqual(client.get(f'/api/approvals/{self.other}').status_code, 200)
        self.assertEqual(client.put(f'/api/approvals/{self.own}', json={'remarks': 'mine'}).status_code, 200)
        self.assertEqual(client.patch(f'/api/approvals/{self.own}/status', json={'new_status': 'Under Review', 'remarks': 'r'}).status_code, 200)
        self.assertEqual(client.post('/api/deadlines/verify', json={
            'approval_id': self.own, 'statutory_act_reference': 'Act', 'verified_deadline_date': '2027-01-01'}).status_code, 403)

    def test_03_executive_creates_approvals_assigned_to_themself(self):
        client = self.as_user('legal_exec')
        res = client.post('/api/approvals', json={'project_id': 1, 'authority_id': 1, 'approval_type': 'Self assigned',
                                                  'assigned_to_id': 2})   # tries to hand it to the manager
        self.assertEqual(res.status_code, 201)
        row = self.one("SELECT assigned_to_id, assigned_to_name FROM approvals WHERE id=?", (res.json['id'],))
        self.assertEqual((row['assigned_to_id'], row['assigned_to_name']), (EXEC_ID, EXEC_NAME))
        # They can then manage what they created.
        self.assertEqual(client.patch(f"/api/approvals/{res.json['id']}/status", json={'new_status': 'Ready for Submission', 'remarks': 'r'}).status_code, 409)  # needs a document first


    def test_04_executive_document_rules(self):
        client = self.as_user('legal_exec')
        project_level = vs.post_document(client, vs.make_pdf(), 'project.pdf', title='Project level')
        on_own = vs.post_document(client, vs.make_pdf(), 'mine.pdf', title='On mine', approval_id=self.own)
        self.assertEqual((project_level.status_code, on_own.status_code), (201, 201))
        # Cannot delete someone else's document on someone else's approval; can delete their own upload.
        self.assertEqual(client.delete(f'/api/documents/{self.foreign_doc}').status_code, 403)
        self.assertIsNotNone(self.one("SELECT id FROM documents WHERE id=?", (self.foreign_doc,)))
        self.assertEqual(client.delete(f"/api/documents/{project_level.json['id']}").status_code, 200)
        self.assertIsNone(self.one("SELECT id FROM documents WHERE id=?", (project_level.json['id'],)))
        # Verifying documents stays a manager action.
        self.assertEqual(client.patch(f"/api/documents/{on_own.json['id']}/verify", json={'verification_status': 'Verified'}).status_code, 403)
        self.assertEqual(self.as_user('legal_manager').patch(f"/api/documents/{on_own.json['id']}/verify",
                                                             json={'verification_status': 'Verified'}).status_code, 200)

    def test_05_executive_cannot_reassign_or_review(self):
        client = self.as_user('legal_exec')
        self.assertEqual(client.patch(f'/api/approvals/{self.own}/assign', json={'assigned_to_id': 2}).status_code, 403)
        self.assertEqual(client.post(f'/api/approvals/{self.own}/internal-review', json={'internal_review_status': 'Review Approved'}).status_code, 403)
        self.assertEqual(self.one("SELECT assigned_to_id AS n FROM approvals WHERE id=?", (self.own,))['n'], EXEC_ID)

    # -- Legal Manager --------------------------------------------------------------------
    def test_06_manager_supervises_all_work(self):
        client = self.as_user('legal_manager')
        self.assertEqual(client.put(f'/api/approvals/{self.other}', json={'remarks': 'supervised'}).status_code, 200)
        # `other` is Ready for Submission; advancing to Submitted is a valid workflow step.
        self.assertEqual(client.patch(f'/api/approvals/{self.other}/status', json={'new_status': 'Submitted', 'remarks': 'r'}).status_code, 200)
        self.assertEqual(client.patch(f'/api/approvals/{self.own}/assign', json={'assigned_to_id': 4, 'remarks': 'rebalancing'}).status_code, 200)
        self.assertEqual(self.one("SELECT assigned_to_id AS n FROM approvals WHERE id=?", (self.own,))['n'], 4)
        self.assertEqual(client.post(f'/api/approvals/{self.other}/internal-review', json={
            'internal_review_status': 'Review Approved', 'internal_review_comments': 'ok'}).status_code, 200)
        review = self.one("SELECT internal_reviewer_id AS i, internal_reviewer_name AS n FROM approvals WHERE id=?", (self.other,))
        self.assertEqual((review['i'], review['n']), (2, 'Pooja Nambiar'))   # the signed-in manager
        self.assertEqual(client.get('/api/reports/summary').status_code, 200)
        # Destructive and administrative actions are Legal Manager capabilities.
        self.assertEqual(client.delete(f'/api/approvals/{self.other}').status_code, 200)
        self.assertEqual(client.post('/api/users', json={'name': 'A B', 'email': 'ab@example.test', 'role': 'Legal Executive'}).status_code, 201)

    def test_07_executive_cannot_administer_users_or_delete_approvals(self):
        client = self.as_user('legal_exec')
        self.assertEqual(client.post('/api/users', json={'name': 'Nope', 'email': 'nope@example.test',
                                                         'role': 'Legal Executive'}).status_code, 403)
        self.assertEqual(client.delete(f'/api/approvals/{self.other}').status_code, 403)
        self.assertEqual(client.post('/api/projects', json={
            'code': 'EXEC-NO', 'name': 'Blocked', 'location': 'X', 'project_manager': 'Y',
            'start_date': '2026-01-01', 'status': 'Planning'}).status_code, 403)

    def test_08_legal_manager_keeps_full_access(self):
        client = self.as_user('admin')   # username admin; role Legal Manager after seed
        created = client.post('/api/users', json={'name': 'New Person', 'email': 'new.person@example.test', 'role': 'Legal Executive'})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(client.post('/api/users', json={'name': 'Bad', 'email': 'bad@example.test', 'role': 'Superuser'}).status_code, 400)
        self.assertEqual(client.delete(f'/api/approvals/{self.other}').status_code, 200)
        self.assertEqual(client.get('/api/reports/summary').status_code, 200)

    # -- Notifications -------------------------------------------------------------------------
    def test_09_notifications_are_filtered_and_read_state_is_per_user(self):
        admin, manager, execu = self.as_user('admin'), self.as_user('legal_manager'), self.as_user('legal_exec')
        everything = admin.get('/api/notifications').json
        mine = execu.get('/api/notifications').json
        self.assertGreater(len(everything['notifications']), len(mine['notifications']))
        assigned_to_exec = {r['id'] for r in _rows("SELECT id FROM approvals WHERE assigned_to_id = ?", (EXEC_ID,))}
        for n in mine['notifications']:
            self.assertTrue(n['approval_id'] is None or n['approval_id'] in assigned_to_exec, n)
        # An executive cannot mark a notification about someone else's approval.
        hidden = next(n for n in everything['notifications'] if n['approval_id'] and n['approval_id'] not in assigned_to_exec)
        self.assertEqual(execu.patch(f"/api/notifications/{hidden['id']}/read").status_code, 404)

        # One person marking everything read does not clear it for anyone else.
        admin_unread, exec_unread = everything['unread_count'], mine['unread_count']
        self.assertGreater(admin_unread, 0)
        manager.post('/api/notifications/mark-all-read')
        self.assertEqual(manager.get('/api/notifications').json['unread_count'], 0)
        self.assertEqual(admin.get('/api/notifications').json['unread_count'], admin_unread)
        self.assertEqual(execu.get('/api/notifications').json['unread_count'], exec_unread)
        execu.post('/api/notifications/mark-all-read')
        self.assertEqual(execu.get('/api/notifications').json['unread_count'], 0)
        self.assertEqual(admin.get('/api/notifications').json['unread_count'], admin_unread)


def _rows(sql, params=()):
    conn = _db()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


class TestDevAccountsAndDatabaseSafety(AuthTestCase):
    def test_01_accounts_attach_to_sample_employees_with_the_right_roles(self):
        rows = {r['username']: r for r in _rows("SELECT id, username, role, email FROM users WHERE username IS NOT NULL")}
        self.assertEqual(set(rows), set(ROLE_OF))
        for username, role in ROLE_OF.items():
            self.assertEqual(rows[username]['role'], role)
        self.assertEqual(rows['legal_exec']['id'], EXEC_ID)
        # Nothing was added: the sample employees were reused.
        self.assertEqual(self.one("SELECT COUNT(*) AS n FROM users")['n'], 5)

    def test_02_rerun_keeps_passwords_and_reset_changes_them(self):
        before = {r['username']: r['password_hash'] for r in _rows("SELECT username, password_hash FROM users WHERE username IS NOT NULL")}
        again = ensure_dev_accounts(vs._TEMP_DB)
        self.assertTrue(all(status == 'exists' and password is None for status, password in again.values()))
        self.assertEqual(before, {r['username']: r['password_hash'] for r in _rows("SELECT username, password_hash FROM users WHERE username IS NOT NULL")})
        reset = ensure_dev_accounts(vs._TEMP_DB, reset=True)
        for username, (status, password) in reset.items():
            self.assertEqual(status, 'reset')
            self.assertGreaterEqual(len(password), auth.MIN_PASSWORD_LENGTH)
            self.assertNotEqual(password, PASSWORDS[username])
        client = self.anonymous()
        self.assertEqual(client.post('/api/auth/login', json={'username': 'admin', 'password': PASSWORDS['admin']}).status_code, 401)
        self.assertEqual(client.post('/api/auth/login', json={'username': 'admin', 'password': reset['admin'][1]}).status_code, 200)

    def test_03_weak_password_is_refused(self):
        with self.assertRaises(ValueError):
            ensure_dev_accounts(vs._TEMP_DB, passwords={'admin': 'short'}, reset=True)

    def test_04_credentials_survive_a_reseed(self):
        populate_sample_data(vs._TEMP_DB, vs._TEMP_UPLOADS)
        self.assertEqual(self.anonymous().post('/api/auth/login', json={'username': 'legal_exec', 'password': PASSWORDS['legal_exec']}).status_code, 200)

    def test_05_migration_is_additive_and_idempotent(self):
        legacy_like = os.path.join(vs._TEMP_DIR, 'old_schema.db')
        conn = sqlite3.connect(legacy_like)
        conn.execute("""CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('Admin', 'Legal Manager', 'Legal Executive', 'Management')),
            department TEXT DEFAULT 'Legal & Regulatory Compliance', avatar TEXT, phone TEXT,
            active INTEGER DEFAULT 1, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
        conn.execute("INSERT INTO users (name, email, role) VALUES ('Old User', 'old@example.test', 'Admin')")
        conn.commit()
        conn.close()
        init_db(legacy_like)
        init_db(legacy_like)       # second run changes nothing
        conn = sqlite3.connect(legacy_like)
        columns = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
        row = conn.execute("SELECT name, email, role, username, password_hash FROM users").fetchall()
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        triggers = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
        conn.close()
        self.assertTrue({'username', 'password_hash', 'failed_login_attempts', 'locked_until', 'last_login_at'} <= columns)
        # ensure_two_role_model migrates Admin → Legal Manager and installs role triggers.
        self.assertEqual(row, [('Old User', 'old@example.test', 'Legal Manager', None, None)])
        self.assertTrue({'auth_sessions', 'notification_reads'} <= tables)
        self.assertTrue({'trg_users_role_insert', 'trg_users_role_update'} <= triggers)

    def test_06_original_database_cannot_be_migrated_or_given_accounts(self):
        before = os.path.getmtime(legacy_db_path()) if os.path.exists(legacy_db_path()) else None
        with self.assertRaises(RuntimeError):
            init_db(legacy_db_path())
        with self.assertRaises(RuntimeError):
            ensure_dev_accounts(legacy_db_path(), passwords=PASSWORDS)
        after = os.path.getmtime(legacy_db_path()) if os.path.exists(legacy_db_path()) else None
        self.assertEqual(before, after)

    def test_07_application_refuses_to_start_on_the_original_database(self):
        env = dict(os.environ)
        env['CSCD_DATABASE_PATH'] = legacy_db_path()
        env['CSCD_UPLOAD_FOLDER'] = vs._TEMP_UPLOADS
        root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
        env['PYTHONPATH'] = os.path.join(root, 'server') + os.pathsep + env.get('PYTHONPATH', '')
        done = subprocess.run([sys.executable, '-c', 'import app'], env=env, cwd=root,
                              capture_output=True, text=True, timeout=60)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Refusing to start', done.stderr + done.stdout)

    def test_08_no_hardcoded_session_secret_remains(self):
        app_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server', 'app.py')
        with open(app_py, encoding='utf-8') as handle:
            source = handle.read()
        self.assertNotIn('legal-mgmt-system-secret-key', source)


if __name__ == '__main__':
    unittest.main(verbosity=2)
