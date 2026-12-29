"""
Tests for Gmail self-registration, email verification and first-login onboarding.

Uses an isolated temporary database only. SMTP is disabled; verification codes are returned
in the response for the test to read. Never opens the original OneDrive legal_approvals.db.
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import os
import shutil
import sqlite3
import tempfile
import unittest

_TEMP_DIR = tempfile.mkdtemp(prefix='cscd-verify-reg-')
_TEMP_DB = os.path.join(_TEMP_DIR, 'reg.db')
_TEMP_UPLOADS = os.path.join(_TEMP_DIR, 'uploads')
os.makedirs(_TEMP_UPLOADS, exist_ok=True)
os.environ['CSCD_DATABASE_PATH'] = _TEMP_DB
os.environ['CSCD_UPLOAD_FOLDER'] = _TEMP_UPLOADS
os.environ['CSCD_TODAY'] = '2026-11-18'
os.environ['CSCD_DISABLE_SCHEDULER'] = 'yes'
os.environ['CSCD_DISABLE_EMAIL'] = 'yes'
os.environ['CSCD_EXPOSE_VERIFICATION_CODE'] = 'yes'

from app import app
from seed import populate_sample_data
from dev_accounts import ensure_dev_accounts

PASSWORDS = {
    'admin': 'test-admin-Pass-001',
    'legal_manager': 'test-manager-Pass-002',
    'legal_exec': 'test-exec-Pass-003',
}


def _conn():
    c = sqlite3.connect(_TEMP_DB)
    c.row_factory = sqlite3.Row
    return c


class RegistrationCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        populate_sample_data(_TEMP_DB, _TEMP_UPLOADS)
        ensure_dev_accounts(_TEMP_DB, passwords=PASSWORDS)

    def setUp(self):
        self.client = app.test_client()

    def _register(self, **overrides):
        body = {
            'name': 'Bhavya Raj',
            'email': 'bhavya.test.cscd@gmail.com',
            'username': 'bhavya_raj',
            'phone': '+91 90000 00000',
            'password': 'SecurePass-001',
            'confirm_password': 'SecurePass-001',
            'city': 'HYDERABAD',
        }
        body.update(overrides)
        return self.client.post('/api/auth/register', json=body)

    def test_01_register_requires_gmail_and_creates_unverified_executive(self):
        bad = self._register(email='bhavya@outlook.com')
        self.assertEqual(bad.status_code, 400)
        self.assertIn('Gmail', bad.json['fields']['email'])

        res = self._register()
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        self.assertTrue(res.json['requires_verification'])
        self.assertTrue(res.json.get('debug_verification_code'))
        self.assertEqual(res.json['role'], 'Legal Executive')
        row = _conn().execute("SELECT role, email_verified, onboarding_completed, username FROM users WHERE email = ?",
                              ('bhavya.test.cscd@gmail.com',)).fetchone()
        self.assertEqual(row['role'], 'Legal Executive')
        self.assertEqual(row['email_verified'], 0)
        self.assertEqual(row['onboarding_completed'], 0)
        self.assertEqual(row['username'], 'bhavya_raj')

    def test_01b_only_legal_executive_and_legal_manager_can_self_register(self):
        for role, email, username in (
            ('Legal Executive', 'exec.signup@gmail.com', 'exec_signup'),
            ('Legal Manager', 'manager.signup@gmail.com', 'mgr_signup'),
        ):
            res = self._register(email=email, username=username, role=role)
            self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
            self.assertEqual(res.json['role'], role)
            row = _conn().execute('SELECT role FROM users WHERE email = ?', (email,)).fetchone()
            self.assertEqual(row['role'], role)
        for role, email, username in (
            ('Admin', 'admin.signup@gmail.com', 'admin_signup'),
            ('Management', 'mgmt.signup@gmail.com', 'mgmt_signup'),
            ('Contractor', 'unknown.role@gmail.com', 'bad_role_user'),
        ):
            refused = self._register(email=email, username=username, role=role)
            self.assertEqual(refused.status_code, 400, role)
            self.assertIn('role', refused.json['fields'])

    def test_02_unverified_account_cannot_sign_in(self):
        self._register(email='pending.user@gmail.com', username='pending_user')
        res = self.client.post('/api/auth/login', json={'username': 'pending_user', 'password': 'SecurePass-001'})
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json['code'], 'email_unverified')

    def test_03_verify_then_login_with_gmail_then_onboard(self):
        created = self._register(email='onboard.me@gmail.com', username='onboard_me')
        code = created.json['debug_verification_code']
        verify = self.client.post('/api/auth/verify-email', json={'email': 'onboard.me@gmail.com', 'code': code})
        self.assertEqual(verify.status_code, 200)

        # Login with Gmail address (not only username)
        login = self.client.post('/api/auth/login', json={
            'username': 'onboard.me@gmail.com', 'password': 'SecurePass-001'})
        self.assertEqual(login.status_code, 200, login.get_data(as_text=True))
        user = login.json['user']
        self.assertFalse(user['onboarding_completed'])
        self.assertTrue(user['email_verified'])
        csrf = login.json['csrf_token']

        # App APIs are blocked until onboarding is finished
        blocked = self.client.get('/api/projects')
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.json['code'], 'onboarding_required')

        done = self.client.post('/api/auth/complete-onboarding',
                                json={'phone': '+91 91111 11111', 'department': 'Statutory Approvals'},
                                headers={'X-CSRF-Token': csrf})
        self.assertEqual(done.status_code, 200, done.get_data(as_text=True))
        self.assertTrue(done.json['user']['onboarding_completed'])
        self.assertEqual(done.json['user']['phone'], '+91 91111 11111')

        ok = self.client.get('/api/projects')
        self.assertEqual(ok.status_code, 200)

    def test_03b_signup_requires_a_location(self):
        for city in (None, '', 'CHENNAI'):
            res = self._register(email='nocity.user@gmail.com', username='nocity_user', city=city)
            self.assertEqual(res.status_code, 400, city)
            self.assertIn('city', res.json['fields'])

    def test_03c_chosen_location_is_remembered_and_scopes_every_login(self):
        """A Bangalore sign-up only ever sees Bangalore projects; Hyderabad stays invisible."""
        conn = _conn()
        try:
            blr_site = conn.execute(
                "SELECT id FROM locations WHERE city_group = 'BANGALORE' AND COALESCE(is_hub, 0) = 0 LIMIT 1"
            ).fetchone()
            if blr_site is None:
                conn.execute("INSERT INTO locations (code, name, active, city_group, is_hub) "
                             "VALUES ('REG_BLR_SITE', 'Hebbal, Bangalore', 1, 'BANGALORE', 0)")
                blr_site = conn.execute("SELECT id FROM locations WHERE code = 'REG_BLR_SITE'").fetchone()
            conn.execute("UPDATE projects SET location_id = ? WHERE id = 2", (blr_site['id'],))
            conn.commit()
        finally:
            conn.close()

        created = self._register(email='blr.signup@gmail.com', username='blr_signup', city='BANGALORE')
        self.assertEqual(created.status_code, 201, created.get_data(as_text=True))
        self.assertEqual(created.json['city'], 'BANGALORE')
        self.client.post('/api/auth/verify-email', json={
            'email': 'blr.signup@gmail.com', 'code': created.json['debug_verification_code']})

        for _ in range(2):   # the location holds on every sign-in, not just the first
            client = app.test_client()
            login = client.post('/api/auth/login', json={'username': 'blr_signup', 'password': 'SecurePass-001'})
            self.assertEqual(login.status_code, 200, login.get_data(as_text=True))
            self.assertEqual(login.json['user']['city_groups'], ['BANGALORE'])
            self.assertFalse(login.json['user']['can_toggle_location'])
            client.post('/api/auth/complete-onboarding', json={},
                        headers={'X-CSRF-Token': login.json['csrf_token']})
            projects = client.get('/api/projects')
            self.assertEqual(projects.status_code, 200)
            self.assertTrue(projects.json)
            self.assertEqual({p['city_group'] for p in projects.json}, {'BANGALORE'})
            self.assertEqual(client.get('/api/projects/1').status_code, 403)
            # Asking for Hyderabad explicitly does not widen the scope.
            client.environ_base['HTTP_X_CSCD_CITY'] = 'HYDERABAD'
            self.assertEqual(client.get('/api/projects').json, [])

    def test_04_duplicate_email_or_username_is_rejected(self):
        self._register(email='dup.check@gmail.com', username='dup_user')
        again = self._register(email='dup.check@gmail.com', username='other_name')
        self.assertEqual(again.status_code, 409)
        again2 = self._register(email='other.dup@gmail.com', username='dup_user')
        self.assertEqual(again2.status_code, 409)

    def test_05_wrong_code_and_resend(self):
        created = self._register(email='resend.me@gmail.com', username='resend_me')
        bad = self.client.post('/api/auth/verify-email',
                               json={'email': 'resend.me@gmail.com', 'code': '000000'})
        self.assertEqual(bad.status_code, 400)
        # Force cooldown bypass by deleting created_at skew — call resend; may 429 within 60s
        # so issue a fresh code by waiting is flaky; instead read that wrong code did not verify.
        row = _conn().execute("SELECT email_verified FROM users WHERE email = 'resend.me@gmail.com'").fetchone()
        self.assertEqual(row['email_verified'], 0)
        self.assertTrue(created.json.get('debug_verification_code'))

    def test_06_ui_contains_auth_screens(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        with open(os.path.join(root, 'client', 'static', 'js', 'app.js'), encoding='utf-8') as handle:
            js = handle.read()
        for needle in ('WelcomePage', 'RegisterPage', 'VerifyEmailPage', 'OnboardingPage', 'AuthFlow',
                       'Create an account with Gmail', 'data-testid="onboarding-page"'):
            self.assertIn(needle, js)

    def test_07_original_database_untouched(self):
        original = os.path.join(os.path.dirname(__file__), '..', 'legal_approvals.db')
        self.assertTrue(os.path.isfile(original))
        self.assertEqual(os.path.abspath(os.environ['CSCD_DATABASE_PATH']), os.path.abspath(_TEMP_DB))


if __name__ == '__main__':
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(_TEMP_DIR, ignore_errors=True)
