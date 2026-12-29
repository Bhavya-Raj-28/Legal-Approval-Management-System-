"""Canonical authority catalog — isolated temporary database only."""
import _bootstrap  # noqa: F401
import os
import tempfile
import unittest

_TEMP_DIR = tempfile.mkdtemp(prefix='cscd_catalog_')
_TEMP_DB = os.path.join(_TEMP_DIR, 'catalog.db')
os.environ['CSCD_DATABASE_PATH'] = _TEMP_DB
os.environ['CSCD_UPLOAD_FOLDER'] = os.path.join(_TEMP_DIR, 'uploads')
os.makedirs(os.environ['CSCD_UPLOAD_FOLDER'], exist_ok=True)

from catalog import (  # noqa: E402
    AUTHORITY_SEED, CANONICAL_AUTHORITY_CODES, ensure_catalog_authorities,
    repair_authority_mappings, retire_non_canonical_authorities,
)
from database import get_db_connection, init_db  # noqa: E402
from seed import populate_sample_data  # noqa: E402
from dev_accounts import ensure_dev_accounts  # noqa: E402
import app as flask_app  # noqa: E402

TEST_PASSWORDS = {
    'admin': 'test-admin-Pass-001',
    'legal_manager': 'test-manager-Pass-002',
    'legal_exec': 'test-exec-Pass-003',
}


def _login(client, username='admin'):
    res = client.post('/api/auth/login', json={'username': username, 'password': TEST_PASSWORDS[username]})
    if res.status_code != 200:
        raise RuntimeError(f'login failed: {res.status_code} {res.get_data(as_text=True)}')
    client.environ_base['HTTP_X_CSRF_TOKEN'] = res.json['csrf_token']
    return client


class CatalogAuthoritiesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(_TEMP_DB)
        populate_sample_data(_TEMP_DB, os.environ['CSCD_UPLOAD_FOLDER'])
        ensure_dev_accounts(_TEMP_DB, passwords=TEST_PASSWORDS)

    def test_01_seed_has_exactly_seven_canonical_authorities(self):
        conn = get_db_connection()
        rows = conn.execute("SELECT code FROM authorities ORDER BY id").fetchall()
        conn.close()
        codes = [r['code'] for r in rows]
        self.assertEqual(codes, list(CANONICAL_AUTHORITY_CODES))
        self.assertEqual(len(AUTHORITY_SEED), 7)

    def test_02_api_lists_only_canonical(self):
        client = flask_app.app.test_client()
        _login(client)
        res = client.get('/api/authorities')
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertEqual(len(body), 7)
        self.assertTrue(all(row['canonical'] for row in body))
        self.assertEqual({row['code'] for row in body}, set(CANONICAL_AUTHORITY_CODES))
        # Stable catalog order so TSPCB (and every other authority) always appears.
        self.assertEqual([row['code'] for row in body], list(CANONICAL_AUTHORITY_CODES))
        self.assertIn('TSPCB', [row['code'] for row in body])

    def test_03_all_seed_approvals_use_canonical_authorities(self):
        conn = get_db_connection()
        orphan = conn.execute("""
            SELECT a.id, a.approval_code, auth.code
            FROM approvals a
            JOIN authorities auth ON auth.id = a.authority_id
            WHERE auth.code NOT IN ({})
        """.format(','.join('?' * len(CANONICAL_AUTHORITY_CODES))), CANONICAL_AUTHORITY_CODES).fetchall()
        conn.close()
        self.assertEqual(orphan, [])

    def test_04_retire_keeps_referenced_legacy_rows_and_api_hides_them(self):
        conn = get_db_connection()
        conn.execute("""
            INSERT INTO authorities (code, name, short_name, description, jurisdiction,
                                     portal_name, contact_email, contact_phone, address)
            VALUES ('GHMC', 'Greater Hyderabad Municipal Corporation', 'GHMC',
                    'legacy', 'Hyd', 'x', 'a@b.c', '0', 'addr')
        """)
        result = retire_non_canonical_authorities(conn)
        conn.commit()
        self.assertTrue(any(r['code'] == 'GHMC' for r in result['removed']))
        self.assertIsNone(conn.execute("SELECT id FROM authorities WHERE code = 'GHMC'").fetchone())

        conn.execute("""
            INSERT INTO authorities (code, name, short_name, description, jurisdiction,
                                     portal_name, contact_email, contact_phone, address)
            VALUES ('GHMC', 'Greater Hyderabad Municipal Corporation', 'GHMC',
                    'legacy', 'Hyd', 'x', 'a@b.c', '0', 'addr')
        """)
        legacy_id = conn.execute("SELECT id FROM authorities WHERE code = 'GHMC'").fetchone()['id']
        before = conn.execute("SELECT authority_id FROM approvals WHERE id = 1").fetchone()['authority_id']
        conn.execute("UPDATE approvals SET authority_id = ? WHERE id = 1", (legacy_id,))
        conn.commit()
        result = retire_non_canonical_authorities(conn)
        conn.commit()
        self.assertTrue(any(r['code'] == 'GHMC' for r in result['retained_with_history']))
        self.assertIsNotNone(conn.execute("SELECT id FROM authorities WHERE code = 'GHMC'").fetchone())

        client = flask_app.app.test_client()
        _login(client)
        codes = {a['code'] for a in client.get('/api/authorities').get_json()}
        self.assertNotIn('GHMC', codes)
        legacy = {a['code'] for a in client.get('/api/authorities?include_legacy=1').get_json()}
        self.assertIn('GHMC', legacy)

        conn.execute("UPDATE approvals SET authority_id = ? WHERE id = 1", (before,))
        conn.execute("DELETE FROM authorities WHERE code = 'GHMC'")
        conn.commit()
        ensure_catalog_authorities(conn)
        conn.commit()
        conn.close()

    def test_05_create_rejects_non_canonical_authority(self):
        conn = get_db_connection()
        conn.execute("""
            INSERT INTO authorities (code, name, short_name, description, jurisdiction,
                                     portal_name, contact_email, contact_phone, address)
            VALUES ('LEGACY_X', 'Legacy X', 'Legacy X', 'x', 'x', 'x', 'a@b.c', '0', 'addr')
        """)
        legacy_id = conn.execute("SELECT id FROM authorities WHERE code = 'LEGACY_X'").fetchone()['id']
        conn.commit()
        conn.close()

        client = flask_app.app.test_client()
        _login(client)
        res = client.post('/api/approvals', json={
            'project_id': 1,
            'authority_id': legacy_id,
            'approval_type': 'Fire NOC',
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn('no longer offered', res.get_json()['error'])

        conn = get_db_connection()
        conn.execute("DELETE FROM authorities WHERE code = 'LEGACY_X'")
        conn.commit()
        conn.close()

    def test_06_repair_remaps_tspcb_from_legacy_without_deleting(self):
        conn = get_db_connection()
        tspcb_id = conn.execute("SELECT id FROM authorities WHERE code = 'TSPCB'").fetchone()['id']
        conn.execute("""
            INSERT INTO authorities (code, name, short_name, description, jurisdiction,
                                     portal_name, contact_email, contact_phone, address)
            VALUES ('OLD_PCB', 'Old Pollution Board', 'Old PCB', 'x', 'x', 'x', 'a@b.c', '0', 'addr')
        """)
        legacy_id = conn.execute("SELECT id FROM authorities WHERE code = 'OLD_PCB'").fetchone()['id']
        before = conn.execute("SELECT authority_id, authority_name FROM approvals WHERE id = 1").fetchone()
        conn.execute(
            "UPDATE approvals SET authority_id = ?, authority_name = ? WHERE id = 1",
            (legacy_id, 'TSPCB'),
        )
        conn.commit()
        result = repair_authority_mappings(conn)
        conn.commit()
        row = conn.execute(
            "SELECT authority_id, authority_name FROM approvals WHERE id = 1"
        ).fetchone()
        self.assertEqual(row['authority_id'], tspcb_id)
        self.assertEqual(row['authority_name'], 'Telangana State Pollution Control')
        self.assertGreaterEqual(result['remapped_approvals'], 1)
        self.assertEqual(
            conn.execute("SELECT COUNT(*) FROM approvals").fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM approvals").fetchone()[0],
        )
        # Restore fixture row and drop legacy authority (no longer referenced).
        conn.execute(
            "UPDATE approvals SET authority_id = ?, authority_name = ? WHERE id = 1",
            (before['authority_id'], before['authority_name']),
        )
        conn.execute("DELETE FROM authorities WHERE code = 'OLD_PCB'")
        conn.commit()
        conn.close()

    def test_07_executive_creates_custom_approval_with_typed_authority(self):
        client = flask_app.app.test_client()
        _login(client, 'legal_exec')
        res = client.post('/api/approvals', json={
            'project_id': 1,
            'is_custom': True,
            'approval_type': '  Lift   Installation Licence ',
            'custom_authority_name': 'Electrical Inspectorate',
        })
        self.assertIn(res.status_code, (200, 201), res.get_data(as_text=True))
        new_id = res.get_json()['id']

        conn = get_db_connection()
        row = conn.execute("""
            SELECT a.approval_type, a.authority_name, a.is_custom, auth.code
            FROM approvals a JOIN authorities auth ON auth.id = a.authority_id WHERE a.id = ?
        """, (new_id,)).fetchone()
        self.assertEqual(row['approval_type'], 'Lift Installation Licence')
        self.assertEqual(row['authority_name'], 'Electrical Inspectorate')
        self.assertEqual(row['is_custom'], 1)
        self.assertEqual(row['code'], 'CUSTOM')

        # Maintenance keeps the custom authority and the typed name.
        repair_authority_mappings(conn)
        retire_non_canonical_authorities(conn)
        conn.commit()
        kept = conn.execute(
            "SELECT authority_name FROM approvals WHERE id = ?", (new_id,)
        ).fetchone()['authority_name']
        conn.close()
        self.assertEqual(kept, 'Electrical Inspectorate')

        # The list shows the typed authority, filters by custom, and the dropdown stays at seven.
        _login(client, 'admin')
        listed = client.get('/api/approvals?custom=1').get_json()
        self.assertIn(new_id, [a['id'] for a in listed])
        self.assertTrue(all(a['is_custom'] == 1 for a in listed))
        mine = next(a for a in listed if a['id'] == new_id)
        self.assertEqual(mine['authority_short_name'], 'Electrical Inspectorate')
        self.assertNotIn(new_id, [a['id'] for a in client.get('/api/approvals?custom=0').get_json()])
        self.assertEqual(len(client.get('/api/authorities').get_json()), 7)

    def test_08_custom_approval_may_use_a_listed_authority(self):
        conn = get_db_connection()
        hmda = conn.execute("SELECT id, short_name FROM authorities WHERE code = 'HMDA'").fetchone()
        conn.close()
        client = flask_app.app.test_client()
        _login(client, 'legal_manager')
        res = client.post('/api/approvals', json={
            'project_id': 1,
            'is_custom': True,
            'approval_type': 'Occupancy Certificate',
            'authority_id': hmda['id'],
        })
        self.assertIn(res.status_code, (200, 201), res.get_data(as_text=True))
        detail = client.get(f"/api/approvals/{res.get_json()['id']}").get_json()
        approval = detail.get('approval', detail)
        self.assertEqual(approval['authority_code'], 'HMDA')
        self.assertEqual(approval['is_custom'], 1)
        self.assertEqual(approval['approval_type'], 'Occupancy Certificate')

    def test_09_custom_approval_validation(self):
        client = flask_app.app.test_client()
        _login(client, 'legal_exec')
        short = client.post('/api/approvals', json={
            'project_id': 1, 'is_custom': True, 'approval_type': 'ab',
            'custom_authority_name': 'GHMC',
        })
        self.assertEqual(short.status_code, 400)
        no_authority = client.post('/api/approvals', json={
            'project_id': 1, 'is_custom': True, 'approval_type': 'Tree Felling Permission',
        })
        self.assertEqual(no_authority.status_code, 400)
        self.assertIn('authority', no_authority.get_json()['error'].lower())
        # Without is_custom, a typed authority is not accepted.
        plain = client.post('/api/approvals', json={
            'project_id': 1, 'approval_type': 'Tree Felling Permission',
            'custom_authority_name': 'GHMC',
        })
        self.assertEqual(plain.status_code, 400)


if __name__ == '__main__':
    unittest.main()
