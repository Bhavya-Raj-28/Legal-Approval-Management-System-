"""
Location isolation: every role, Legal Managers included, sees and is alerted about only the
projects / approvals / documents in the cities assigned to them.

Isolated temporary database only. Never opens the original OneDrive legal_approvals.db.
"""
import _bootstrap  # noqa: F401
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import timedelta

_TEMP_DIR = tempfile.mkdtemp(prefix='cscd-verify-locations-')
_TEMP_DB = os.path.join(_TEMP_DIR, 'locations.db')
_TEMP_UPLOADS = os.path.join(_TEMP_DIR, 'uploads')
os.makedirs(_TEMP_UPLOADS, exist_ok=True)
os.environ['CSCD_DATABASE_PATH'] = _TEMP_DB
os.environ['CSCD_UPLOAD_FOLDER'] = _TEMP_UPLOADS
os.environ['CSCD_TODAY'] = '2026-11-18'
os.environ['CSCD_DISABLE_SCHEDULER'] = 'yes'
os.environ['CSCD_DISABLE_EMAIL'] = 'yes'

from seed import populate_sample_data
from locations import (
    ensure_location_schema, set_user_locations, list_city_hubs, location_ids_for_city,
    user_location_ids, user_city_codes,
)
from notifications import plan_notifications, create_notifications, app_today
import mail
from catalog import ensure_catalog_authorities
from assignees import set_assignees, ensure_assignee_schema
from dev_accounts import ensure_dev_accounts

# Local copies — do not import verify_system (it rewrites CSCD_DATABASE_PATH on import).
TEST_PASSWORDS = {
    'admin': 'test-admin-Pass-001',
    'legal_manager': 'test-manager-Pass-002',
    'legal_exec': 'test-exec-Pass-003',
}

TODAY = app_today()
DAY7 = (TODAY + timedelta(days=7)).isoformat()

HYD_PROJECT = 1
BLR_PROJECT = 2
HYD_APPROVAL = 2
BLR_APPROVAL = 8


def login_client(client, username):
    res = client.post('/api/auth/login', json={'username': username, 'password': TEST_PASSWORDS[username]})
    if res.status_code != 200:
        raise RuntimeError(f'Test login as {username} failed: {res.status_code} {res.get_data(as_text=True)}')
    client.environ_base['HTTP_X_CSRF_TOKEN'] = res.json['csrf_token']
    client.environ_base.pop('HTTP_X_CSCD_CITY', None)
    return client


def _conn():
    conn = sqlite3.connect(_TEMP_DB, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def _uid(conn, username):
    return conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()['id']


class LocationIsolationCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        populate_sample_data(_TEMP_DB, _TEMP_UPLOADS)
        ensure_dev_accounts(_TEMP_DB, passwords=TEST_PASSWORDS)
        conn = _conn()
        try:
            ensure_location_schema(conn)
            ensure_catalog_authorities(conn)
            ensure_assignee_schema(conn)

            cls.hyd_hub = conn.execute("SELECT id FROM locations WHERE code = 'HYDERABAD'").fetchone()['id']
            cls.blr_hub = conn.execute("SELECT id FROM locations WHERE code = 'BANGALORE'").fetchone()['id']
            conn.execute(
                "INSERT INTO locations (code, name, active, city_group, is_hub) "
                "VALUES ('WHITEFIELD_BLR', 'Whitefield, Bangalore', 1, 'BANGALORE', 0)")
            cls.blr_site = conn.execute(
                "SELECT id FROM locations WHERE code = 'WHITEFIELD_BLR'").fetchone()['id']
            conn.execute("UPDATE projects SET location = 'Whitefield, Bangalore', location_id = ? WHERE id = ?",
                         (cls.blr_site, BLR_PROJECT))
            cls.hyd_site = conn.execute(
                "SELECT location_id FROM projects WHERE id = ?", (HYD_PROJECT,)).fetchone()['location_id']

            cls.mgr_both = _uid(conn, 'admin')
            cls.mgr_blr = _uid(conn, 'legal_manager')
            cls.exec_hyd = _uid(conn, 'legal_exec')
            set_user_locations(conn, cls.mgr_both, [cls.hyd_hub, cls.blr_hub])
            set_user_locations(conn, cls.mgr_blr, [cls.blr_hub])
            set_user_locations(conn, cls.exec_hyd, [cls.hyd_hub])
            cls.exec_blr = conn.execute(
                "SELECT id FROM users WHERE role = 'Legal Executive' AND id != ? ORDER BY id LIMIT 1",
                (cls.exec_hyd,)).fetchone()['id']
            set_user_locations(conn, cls.exec_blr, [cls.blr_hub])
            # Every other seeded manager is Hyderabad-only so manager alert sets stay predictable.
            for r in conn.execute("SELECT id FROM users WHERE role = 'Legal Manager' AND id NOT IN (?, ?)",
                                  (cls.mgr_both, cls.mgr_blr)).fetchall():
                set_user_locations(conn, r['id'], [cls.hyd_hub])

            aai = conn.execute("SELECT id FROM authorities WHERE code = 'AAI'").fetchone()['id']
            conn.execute(
                "UPDATE approvals SET official_deadline = NULL, validity_expiry_date = NULL, "
                "renewal_due_date = NULL, renewal_required = 0")
            for approval_id, project_id in ((HYD_APPROVAL, HYD_PROJECT), (BLR_APPROVAL, BLR_PROJECT)):
                conn.execute(
                    "UPDATE approvals SET project_id = ?, approval_type = 'NOC for Height Clearance', "
                    "authority_id = ?, authority_name = 'AAI', validity_expiry_date = ?, "
                    "current_status = 'Approved', renewal_required = 1, "
                    "internal_reviewer_id = NULL, assigned_by_name = NULL WHERE id = ?",
                    (project_id, aai, DAY7, approval_id))
            set_assignees(conn, HYD_APPROVAL, [cls.exec_hyd], assigned_by_name='Test')
            set_assignees(conn, BLR_APPROVAL, [cls.exec_blr], assigned_by_name='Test')
            # A stale cross-city assignment left over from before isolation.
            conn.execute("INSERT OR IGNORE INTO approval_assignees (approval_id, user_id) VALUES (?, ?)",
                         (BLR_APPROVAL, cls.exec_hyd))
            for uid, email in ((cls.exec_hyd, 'exec-hyd@example.com'), (cls.exec_blr, 'exec-blr@example.com'),
                               (cls.mgr_both, 'mgr-both@example.com'), (cls.mgr_blr, 'mgr-blr@example.com')):
                conn.execute("UPDATE users SET email = ?, active = 1 WHERE id = ?", (email, uid))

            hyd_doc = conn.execute(
                "SELECT id FROM documents WHERE project_id = ? ORDER BY id LIMIT 1", (HYD_PROJECT,)).fetchone()
            if hyd_doc is None:
                conn.execute(
                    "INSERT INTO documents (document_code, title, category, project_id, file_path, file_size, "
                    "version, uploaded_by, verification_status) VALUES ('DOC-LOC-HYD', 'Hyd only', "
                    "'Supporting Documents', ?, 'missing.pdf', '1 KB', 'v1.0', 'Tester', 'Pending')",
                    (HYD_PROJECT,))
                hyd_doc = conn.execute("SELECT id FROM documents WHERE document_code = 'DOC-LOC-HYD'").fetchone()
            cls.hyd_doc = hyd_doc['id']
            conn.commit()
        finally:
            conn.close()

    # ---- model ---------------------------------------------------------------------------------

    def test_01_hubs_expand_to_their_city_only(self):
        conn = _conn()
        try:
            self.assertEqual([h['code'] for h in list_city_hubs(conn)], ['HYDERABAD', 'BANGALORE'])
            self.assertIn(self.blr_site, location_ids_for_city(conn, 'BANGALORE'))
            self.assertNotIn(self.blr_site, location_ids_for_city(conn, 'HYDERABAD'))
            blr_mgr = user_location_ids(conn, self.mgr_blr, 'Legal Manager')
            self.assertIn(self.blr_site, blr_mgr)
            self.assertNotIn(self.hyd_site, blr_mgr)
            self.assertEqual(user_city_codes(conn, self.mgr_blr), ['BANGALORE'])
            self.assertEqual(user_city_codes(conn, self.mgr_both), ['HYDERABAD', 'BANGALORE'])
        finally:
            conn.close()

    def test_02_user_without_city_sees_nothing(self):
        conn = _conn()
        try:
            loner = conn.execute(
                "SELECT id FROM users WHERE role = 'Legal Executive' AND id NOT IN (?, ?) ORDER BY id LIMIT 1",
                (self.exec_hyd, self.exec_blr)).fetchone()
            if loner is None:
                self.skipTest('needs a third executive in the seed')
            conn.execute("DELETE FROM user_locations WHERE user_id = ?", (loner['id'],))
            self.assertEqual(user_location_ids(conn, loner['id'], 'Legal Executive'), frozenset())
            conn.rollback()
        finally:
            conn.close()

    # ---- alerts --------------------------------------------------------------------------------

    def test_03_reminders_follow_city_for_every_role(self):
        conn = _conn()
        try:
            planned = plan_notifications(conn, TODAY)
            got = {(p['recipient_user_id'], p['approval_id']) for p in planned if p['approval_id']}
            self.assertIn((self.mgr_both, HYD_APPROVAL), got)
            self.assertIn((self.mgr_both, BLR_APPROVAL), got)
            self.assertIn((self.mgr_blr, BLR_APPROVAL), got)
            self.assertNotIn((self.mgr_blr, HYD_APPROVAL), got)
            self.assertIn((self.exec_hyd, HYD_APPROVAL), got)
            self.assertIn((self.exec_blr, BLR_APPROVAL), got)
            # The stale cross-city assignment must not leak the Bangalore approval.
            self.assertNotIn((self.exec_hyd, BLR_APPROVAL), got)
        finally:
            conn.close()

    def test_04_emails_follow_city_for_every_role(self):
        conn = _conn()
        try:
            planned = mail.plan_deadline_emails(conn, TODAY)
            hyd = {p['recipient_user_id'] for p in planned if p['approval_id'] == HYD_APPROVAL}
            blr = {p['recipient_user_id'] for p in planned if p['approval_id'] == BLR_APPROVAL}
            self.assertIn(self.mgr_both, hyd)
            self.assertNotIn(self.mgr_blr, hyd)
            self.assertIn(self.mgr_blr, blr)
            self.assertIn(self.exec_blr, blr)
            self.assertNotIn(self.exec_hyd, blr)
        finally:
            conn.close()

    def test_05_direct_notifications_drop_out_of_city_recipients(self):
        conn = _conn()
        try:
            n = create_notifications(
                conn, HYD_APPROVAL, HYD_PROJECT, 'TEST CROSS-CITY', 'Hyderabad only', 'INFO',
                [self.mgr_both, self.mgr_blr, self.exec_hyd, self.exec_blr], today=TODAY)
            conn.commit()
            got = {r['recipient_user_id'] for r in conn.execute(
                "SELECT recipient_user_id FROM notifications WHERE title = 'TEST CROSS-CITY'").fetchall()}
            self.assertEqual(got, {self.mgr_both, self.exec_hyd})
            self.assertEqual(n, 2)
        finally:
            conn.close()

    def test_06_cannot_assign_executive_from_another_city(self):
        conn = _conn()
        try:
            with self.assertRaises(ValueError):
                set_assignees(conn, HYD_APPROVAL, [self.exec_blr], assigned_by_name='Test')
            conn.rollback()
        finally:
            conn.close()

    # ---- API: a Bangalore-only manager cannot see Hyderabad ------------------------------------

    def test_07_bangalore_manager_lists_only_bangalore(self):
        from app import app
        client = login_client(app.test_client(), 'legal_manager')
        projects = client.get('/api/projects')
        self.assertEqual(projects.status_code, 200)
        ids = {p['id'] for p in projects.json}
        self.assertIn(BLR_PROJECT, ids)
        self.assertNotIn(HYD_PROJECT, ids)
        self.assertTrue(all(p.get('city_group') == 'BANGALORE' for p in projects.json))

        approvals = client.get('/api/approvals')
        self.assertEqual(approvals.status_code, 200)
        approval_rows = approvals.json if isinstance(approvals.json, list) else approvals.json.get('approvals', [])
        self.assertTrue(approval_rows)
        self.assertEqual({a['project_id'] for a in approval_rows}, {BLR_PROJECT})

        docs = client.get('/api/documents')
        self.assertEqual(docs.status_code, 200)
        self.assertNotIn(HYD_PROJECT, {d['project_id'] for d in docs.json})

    def test_08_bangalore_manager_cannot_open_hyderabad_records(self):
        from app import app
        client = login_client(app.test_client(), 'legal_manager')
        self.assertEqual(client.get(f'/api/projects/{HYD_PROJECT}').status_code, 403)
        self.assertEqual(client.get(f'/api/approvals/{HYD_APPROVAL}').status_code, 403)
        self.assertEqual(client.put(f'/api/approvals/{HYD_APPROVAL}', json={'remarks': 'x'}).status_code, 403)
        self.assertEqual(client.get(f'/api/documents/{self.hyd_doc}/preview').status_code, 403)
        self.assertEqual(client.get(f'/api/documents?project_id={HYD_PROJECT}').status_code, 403)
        self.assertEqual(client.get(f'/api/approvals/{BLR_APPROVAL}').status_code, 200)

    def test_09_bangalore_manager_dashboard_and_deadlines_exclude_hyderabad(self):
        from app import app
        conn = _conn()
        try:
            blr_total = conn.execute(
                "SELECT COUNT(*) FROM approvals WHERE project_id IN "
                "(SELECT id FROM projects WHERE location_id IN "
                " (SELECT id FROM locations WHERE city_group = 'BANGALORE'))").fetchone()[0]
        finally:
            conn.close()
        client = login_client(app.test_client(), 'legal_manager')
        stats = client.get('/api/stats')
        self.assertEqual(stats.status_code, 200)
        self.assertEqual(stats.json['kpis']['total_approvals'], blr_total)
        self.assertNotIn(HYD_PROJECT, {p.get('id') for p in stats.json['project_stats']})

        deadlines = client.get('/api/deadlines')
        self.assertEqual(deadlines.status_code, 200)
        body = deadlines.get_data(as_text=True)
        conn = _conn()
        try:
            hyd_code = conn.execute("SELECT approval_code FROM approvals WHERE id = ?",
                                    (HYD_APPROVAL,)).fetchone()['approval_code']
        finally:
            conn.close()
        self.assertNotIn(hyd_code, body)

    def test_10_reports_exclude_other_city(self):
        from app import app
        client = login_client(app.test_client(), 'legal_manager')
        res = client.get('/api/reports/export-csv')
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True)[:300])
        conn = _conn()
        try:
            hyd_name = conn.execute("SELECT name FROM projects WHERE id = ?", (HYD_PROJECT,)).fetchone()['name']
        finally:
            conn.close()
        self.assertNotIn(hyd_name, res.get_data(as_text=True))

    # ---- toggle and assignments ----------------------------------------------------------------

    def test_11_city_header_narrows_a_two_city_manager(self):
        from app import app
        client = login_client(app.test_client(), 'admin')
        both = {p['id'] for p in client.get('/api/projects').json}
        self.assertTrue({HYD_PROJECT, BLR_PROJECT} <= both)
        client.environ_base['HTTP_X_CSCD_CITY'] = 'BANGALORE'
        blr_only = {p['id'] for p in client.get('/api/projects').json}
        self.assertIn(BLR_PROJECT, blr_only)
        self.assertNotIn(HYD_PROJECT, blr_only)
        # The header can never widen scope beyond the user's own cities.
        blr_client = login_client(app.test_client(), 'legal_manager')
        blr_client.environ_base['HTTP_X_CSCD_CITY'] = 'HYDERABAD'
        self.assertEqual(blr_client.get('/api/projects').json, [])
        self.assertEqual(blr_client.get(f'/api/projects/{HYD_PROJECT}').status_code, 403)

    def test_12_no_city_switcher_for_anyone(self):
        from app import app
        client = login_client(app.test_client(), 'admin')
        self.assertFalse(client.get('/api/auth/me').json['user']['can_toggle_location'])
        client = login_client(app.test_client(), 'legal_manager')
        me = client.get('/api/auth/me').json['user']
        self.assertFalse(me['can_toggle_location'])
        self.assertEqual(me['city_groups'], ['BANGALORE'])
        hubs = client.get('/api/locations?hubs=1').json['hubs']
        self.assertEqual([h['code'] for h in hubs], ['BANGALORE'])
        client = login_client(app.test_client(), 'legal_exec')
        self.assertFalse(client.get('/api/auth/me').json['user']['can_toggle_location'])

    def test_13_managers_cannot_grant_or_touch_other_cities(self):
        from app import app
        client = login_client(app.test_client(), 'legal_manager')
        # Granting a city the manager does not hold is refused.
        res = client.put(f'/api/users/{self.exec_blr}/locations', json={'location_ids': [self.hyd_hub]})
        self.assertEqual(res.status_code, 403)
        # A Hyderabad-only user is invisible and untouchable for a Bangalore-only manager.
        listed = client.get('/api/users')
        self.assertEqual(listed.status_code, 200)
        rows = listed.json if isinstance(listed.json, list) else listed.json.get('users', [])
        self.assertNotIn(self.exec_hyd, {u['id'] for u in rows})
        self.assertEqual(client.get(f'/api/users/{self.exec_hyd}/locations').status_code, 403)
        self.assertEqual(client.put(f'/api/users/{self.exec_hyd}/locations',
                                    json={'location_ids': [self.blr_hub]}).status_code, 403)
        # A two-city manager can move people between cities.
        admin = login_client(app.test_client(), 'admin')
        res = admin.put(f'/api/users/{self.exec_blr}/locations',
                        json={'location_ids': [self.blr_hub, self.hyd_hub]})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        res = admin.put(f'/api/users/{self.exec_blr}/locations', json={'location_ids': [self.blr_hub]})
        self.assertEqual(res.status_code, 200)

    def test_14_executive_cannot_change_locations(self):
        from app import app
        client = login_client(app.test_client(), 'legal_exec')
        res = client.put(f'/api/users/{self.exec_hyd}/locations', json={'location_ids': [self.blr_hub]})
        self.assertIn(res.status_code, (401, 403))

    def test_15_projects_can_only_be_registered_in_own_city(self):
        from app import app
        client = login_client(app.test_client(), 'legal_manager')
        base = {'name': 'Isolation Towers', 'project_manager': 'Test PM', 'start_date': '2026-11-01',
                'status': 'Statutory Clearance'}
        denied = client.post('/api/projects', json={**base, 'code': 'ISO-HYD', 'location': 'Kokapet, Hyderabad',
                                                    'city': 'HYDERABAD'})
        self.assertEqual(denied.status_code, 403, denied.get_data(as_text=True))
        ok = client.post('/api/projects', json={**base, 'code': 'ISO-BLR', 'location': 'Sarjapur, Bangalore',
                                                'city': 'BANGALORE'})
        self.assertEqual(ok.status_code, 201, ok.get_data(as_text=True))
        new_id = ok.json['id']
        hyd_exec = login_client(app.test_client(), 'legal_exec')
        self.assertEqual(hyd_exec.get(f'/api/projects/{new_id}').status_code, 403)
        self.assertNotIn(new_id, {p['id'] for p in hyd_exec.get('/api/projects').json})


if __name__ == '__main__':
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(_TEMP_DIR, ignore_errors=True)
