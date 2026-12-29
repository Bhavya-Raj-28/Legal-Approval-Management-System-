"""
Required-document checklist per approval: add names, mark Uploaded / Pending, link a file,
completion summary, permissions, location isolation, timeline entries and clean-up.

Isolated temporary database only.
"""
import _bootstrap  # noqa: F401
import os
import shutil
import sqlite3
import tempfile
import unittest

_TEMP_DIR = tempfile.mkdtemp(prefix='cscd-verify-checklist-')
_TEMP_DB = os.path.join(_TEMP_DIR, 'checklist.db')
_TEMP_UPLOADS = os.path.join(_TEMP_DIR, 'uploads')
os.makedirs(_TEMP_UPLOADS, exist_ok=True)
os.environ['CSCD_DATABASE_PATH'] = _TEMP_DB
os.environ['CSCD_UPLOAD_FOLDER'] = _TEMP_UPLOADS
os.environ['CSCD_TODAY'] = '2026-11-18'
os.environ['CSCD_DISABLE_SCHEDULER'] = 'yes'
os.environ['CSCD_DISABLE_EMAIL'] = 'yes'

from seed import populate_sample_data
from dev_accounts import ensure_dev_accounts
from locations import ensure_location_schema, set_user_locations
from assignees import ensure_assignee_schema, set_assignees

PASSWORDS = {'admin': 'test-admin-Pass-001', 'legal_manager': 'test-manager-Pass-002',
             'legal_exec': 'test-exec-Pass-003'}
HYD_PROJECT, BLR_PROJECT = 1, 2
APPROVAL, OTHER_APPROVAL = 2, 3


def _conn():
    conn = sqlite3.connect(_TEMP_DB)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


class ChecklistCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        populate_sample_data(_TEMP_DB, _TEMP_UPLOADS)
        ensure_dev_accounts(_TEMP_DB, passwords=PASSWORDS)
        conn = _conn()
        try:
            ensure_location_schema(conn)
            ensure_assignee_schema(conn)
            hyd = conn.execute("SELECT id FROM locations WHERE code = 'HYDERABAD'").fetchone()['id']
            blr = conn.execute("SELECT id FROM locations WHERE code = 'BANGALORE'").fetchone()['id']
            conn.execute("UPDATE projects SET location_id = ? WHERE id = ?", (hyd, HYD_PROJECT))
            conn.execute("UPDATE projects SET location_id = ? WHERE id = ?", (blr, BLR_PROJECT))
            conn.execute("UPDATE approvals SET project_id = ? WHERE id IN (?, ?)", (HYD_PROJECT, APPROVAL, OTHER_APPROVAL))
            uid = lambda u: conn.execute("SELECT id FROM users WHERE username = ?", (u,)).fetchone()['id']
            cls.exec_id = uid('legal_exec')
            set_user_locations(conn, uid('admin'), [hyd, blr])
            set_user_locations(conn, uid('legal_manager'), [blr])
            set_user_locations(conn, cls.exec_id, [hyd])
            conn.execute("DELETE FROM approval_assignees WHERE approval_id IN (?, ?)", (APPROVAL, OTHER_APPROVAL))
            conn.execute("UPDATE approvals SET assigned_to_id = NULL, assigned_to_name = NULL WHERE id IN (?, ?)",
                         (APPROVAL, OTHER_APPROVAL))
            for i, approval_id in enumerate((APPROVAL, OTHER_APPROVAL)):
                conn.execute(
                    "INSERT INTO documents (document_code, title, category, document_type, project_id, approval_id, "
                    "file_path, file_size, version, uploaded_by, verification_status) VALUES (?, ?, "
                    "'Supporting Documents', 'PDF', ?, ?, 'missing.pdf', '1 KB', 'v1.0', 'Tester', 'Pending')",
                    (f'DOC-2026-95{i}', f'Site plan {i}', HYD_PROJECT, approval_id))
            cls.doc_id = conn.execute("SELECT id FROM documents WHERE document_code = 'DOC-2026-950'").fetchone()[0]
            cls.other_doc_id = conn.execute("SELECT id FROM documents WHERE document_code = 'DOC-2026-951'").fetchone()[0]
            conn.commit()
        finally:
            conn.close()
        from app import app
        cls.app = app

    def client(self, username):
        c = self.app.test_client()
        res = c.post('/api/auth/login', json={'username': username, 'password': PASSWORDS[username]})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        c.environ_base['HTTP_X_CSRF_TOKEN'] = res.json['csrf_token']
        return c

    def test_01_add_mark_link_and_summary(self):
        mgr = self.client('admin')
        url = f'/api/approvals/{APPROVAL}/checklist'
        self.assertEqual(mgr.get(url).json['summary']['total'], 0)
        for name in ('Site plan', 'Ownership deed', 'Structural certificate'):
            res = mgr.post(url, json={'name': name})
            self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        self.assertEqual(mgr.post(url, json={'name': '  site PLAN '}).status_code, 409)
        self.assertEqual(mgr.post(url, json={'name': ' '}).status_code, 400)

        body = mgr.get(url).json
        self.assertTrue(body['can_edit'])
        self.assertEqual([i['name'] for i in body['items']], ['Site plan', 'Ownership deed', 'Structural certificate'])
        self.assertEqual(body['summary'], {'total': 3, 'uploaded': 0, 'pending': 3, 'percent': 0, 'complete': False})
        site, deed, struct = body['items']

        body = mgr.patch(f"/api/checklist/{deed['id']}", json={'status': 'Uploaded'}).json
        self.assertEqual(body['summary']['uploaded'], 1)
        self.assertEqual(body['summary']['percent'], 33)

        # Linking a file of this approval marks it uploaded; a file of another approval is refused.
        self.assertEqual(mgr.patch(f"/api/checklist/{site['id']}", json={'document_id': self.other_doc_id}).status_code, 400)
        body = mgr.patch(f"/api/checklist/{site['id']}", json={'document_id': self.doc_id}).json
        linked = next(i for i in body['items'] if i['id'] == site['id'])
        self.assertEqual((linked['status'], linked['document_code']), ('Uploaded', 'DOC-2026-950'))
        self.assertEqual(mgr.patch(f"/api/checklist/{struct['id']}", json={'status': 'Done'}).status_code, 400)

        # Back to pending, then complete.
        body = mgr.patch(f"/api/checklist/{deed['id']}", json={'status': 'Pending'}).json
        self.assertEqual(body['summary']['uploaded'], 1)
        mgr.patch(f"/api/checklist/{deed['id']}", json={'status': 'Uploaded'})
        body = mgr.patch(f"/api/checklist/{struct['id']}", json={'status': 'Uploaded'}).json
        self.assertTrue(body['summary']['complete'])
        self.assertEqual(body['summary']['percent'], 100)

        # The approval detail and the approvals list carry the same status.
        detail = mgr.get(f'/api/approvals/{APPROVAL}').json
        self.assertEqual(detail['checklist']['summary']['uploaded'], 3)
        row = next(a for a in mgr.get('/api/approvals').json if a['id'] == APPROVAL)
        self.assertEqual((row['checklist_total'], row['checklist_uploaded']), (3, 3))

        # Rename, then remove.
        self.assertEqual(mgr.patch(f"/api/checklist/{struct['id']}", json={'name': 'Ownership deed'}).status_code, 409)
        body = mgr.patch(f"/api/checklist/{struct['id']}", json={'name': 'Structural stability certificate'}).json
        self.assertIn('Structural stability certificate', [i['name'] for i in body['items']])
        body = mgr.delete(f"/api/checklist/{struct['id']}").json
        self.assertEqual(body['summary']['total'], 2)

        # Every change is on the approval's timeline.
        conn = _conn()
        try:
            kinds = {r[0] for r in conn.execute(
                "SELECT action_type FROM activity_logs WHERE approval_id = ? AND action_type LIKE 'CHECKLIST_%'",
                (APPROVAL,))}
        finally:
            conn.close()
        self.assertEqual(kinds, {'CHECKLIST_ITEM_ADDED', 'CHECKLIST_ITEM_UPDATED', 'CHECKLIST_ITEM_REMOVED'})

    def test_02_deleting_the_linked_file_sets_the_item_back_to_pending(self):
        mgr = self.client('admin')
        res = mgr.post(f'/api/approvals/{OTHER_APPROVAL}/checklist',
                       json={'name': 'Fire plan', 'document_id': self.other_doc_id})
        item = res.json['items'][0]
        self.assertEqual(item['status'], 'Uploaded')
        self.assertEqual(mgr.delete(f'/api/documents/{self.other_doc_id}').status_code, 200)
        item = mgr.get(f'/api/approvals/{OTHER_APPROVAL}/checklist').json['items'][0]
        self.assertEqual((item['status'], item['document_id']), ('Pending', None))

    def test_03_executives_edit_only_assigned_approvals(self):
        ex = self.client('legal_exec')
        url = f'/api/approvals/{OTHER_APPROVAL}/checklist'
        body = ex.get(url).json
        self.assertFalse(body['can_edit'])
        self.assertEqual(ex.post(url, json={'name': 'Affidavit'}).status_code, 403)
        item_id = body['items'][0]['id']
        self.assertEqual(ex.patch(f'/api/checklist/{item_id}', json={'status': 'Uploaded'}).status_code, 403)
        self.assertEqual(ex.delete(f'/api/checklist/{item_id}').status_code, 403)

        conn = _conn()
        try:
            set_assignees(conn, OTHER_APPROVAL, [self.exec_id], assigned_by_name='Test')
            conn.commit()
        finally:
            conn.close()
        self.assertTrue(ex.get(url).json['can_edit'])
        self.assertEqual(ex.post(url, json={'name': 'Affidavit'}).status_code, 201)
        self.assertEqual(ex.patch(f'/api/checklist/{item_id}', json={'status': 'Uploaded'}).status_code, 200)

    def test_04_other_location_cannot_read_or_change(self):
        mgr = self.client('admin')
        item_id = mgr.post(f'/api/approvals/{APPROVAL}/checklist', json={'name': 'Location test'}).json['items'][-1]['id']
        blr = self.client('legal_manager')
        self.assertEqual(blr.get(f'/api/approvals/{APPROVAL}/checklist').status_code, 403)
        self.assertEqual(blr.patch(f'/api/checklist/{item_id}', json={'status': 'Uploaded'}).status_code, 403)
        self.assertEqual(blr.delete(f'/api/checklist/{item_id}').status_code, 403)
        self.assertEqual(mgr.patch('/api/checklist/999999', json={'status': 'Uploaded'}).status_code, 404)

    def test_05_deleting_the_approval_removes_its_checklist(self):
        mgr = self.client('admin')
        self.assertEqual(mgr.delete(f'/api/approvals/{APPROVAL}', json={'reason': 'Duplicate record'}).status_code, 200)
        conn = _conn()
        try:
            left = conn.execute("SELECT COUNT(*) FROM approval_checklist_items WHERE approval_id = ?",
                                (APPROVAL,)).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(left, 0)


if __name__ == '__main__':
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(_TEMP_DIR, ignore_errors=True)
