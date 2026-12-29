"""
Regression tests for bad optional dates and approval-code generation.

Companion to verify_system.py and isolated in the same way: importing verify_system creates a
temporary directory and points CSCD_DATABASE_PATH / CSCD_UPLOAD_FOLDER into it before the
application is imported. Every test starts from a freshly seeded temporary database, and the
directory is deleted when the run finishes. The original and development databases are never
opened.

Run:  python verify_regressions.py
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import csv
import io
import os
import shutil
import sqlite3
import unittest

import verify_system as vs
from dev_accounts import ensure_dev_accounts
from seed import populate_sample_data

app = vs.app

# Values that must never make a read endpoint fail. NULL is covered by passing None.
BAD_DATES = ['', '   ', 'garbage', '2026-13-45', '2026-1-5', '18/11/2026', None]


def _db():
    conn = sqlite3.connect(vs._TEMP_DB)
    conn.row_factory = sqlite3.Row
    return conn


class TestBadDatesAndApprovalCodes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        vs.TestLegalApprovalManagementSystem.setUpClass()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(vs._TEMP_DIR, ignore_errors=True)

    def setUp(self):
        for suffix in ('', '-journal', '-wal', '-shm'):
            try:
                os.remove(vs._TEMP_DB + suffix)
            except FileNotFoundError:
                pass
        populate_sample_data(vs._TEMP_DB, vs._TEMP_UPLOADS)
        ensure_dev_accounts(vs._TEMP_DB, passwords=vs.TEST_PASSWORDS)
        self.client = vs.login_client(app.test_client(), 'admin')

    # -- helpers ---------------------------------------------------------------
    def _insert_bad_rows(self):
        """Insert one approval per bad value, in several statuses, straight into the database."""
        ids = []
        conn = _db()
        n = 0
        for bad in BAD_DATES:
            for status in ('Draft', 'Submitted', 'Under Review', 'Expired'):
                n += 1
                cur = conn.execute("""
                    INSERT INTO approvals (approval_code, project_id, authority_id, approval_type, authority_name,
                        current_status, submission_date, official_deadline, validity_expiry_date,
                        renewal_required, renewal_due_date, expected_approval_date)
                    VALUES (?, 1, 1, 'Bad date fixture', 'X', ?, ?, ?, ?, 1, ?, ?)
                """, (f'BAD-{n}', status, bad, bad, bad, bad, bad))
                ids.append(cur.lastrowid)
        conn.commit()
        conn.close()
        return ids

    def _snapshot(self, where='1=1'):
        conn = _db()
        rows = [tuple(r) for r in conn.execute(f'SELECT * FROM approvals WHERE {where} ORDER BY id')]
        conn.close()
        return rows

    def _new_approval(self, **extra):
        payload = {'project_id': 1, 'authority_id': 1, 'approval_type': 'Regression approval'}
        payload.update(extra)
        res = self.client.post('/api/approvals', json=payload)
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        return res.json

    # -- date handling ----------------------------------------------------------
    def test_01_bad_dates_never_break_read_endpoints(self):
        valid_before = self._snapshot('id <= 25')
        bad_ids = self._insert_bad_rows()
        bad_before = self._snapshot(f'id > 25')

        for url in ('/api/stats', '/api/deadlines', '/api/projects', '/api/approvals',
                    '/api/reports/summary', '/api/projects/1', '/api/approvals/%d' % bad_ids[0]):
            res = self.client.get(url)
            self.assertEqual(res.status_code, 200, f'{url} -> {res.status_code}: {res.get_data(as_text=True)[:200]}')

        for kind in ('all_approvals', 'project_status', 'authority_status', 'pending_overdue', 'employee_assigned'):
            res = self.client.get(f'/api/reports/export-csv?type={kind}')
            self.assertEqual(res.status_code, 200, f'csv {kind} -> {res.status_code}')
            res.close()

        # Reading never rewrites data: valid and bad rows alike are exactly as they were.
        self.assertEqual(self._snapshot('id <= 25'), valid_before)
        self.assertEqual(self._snapshot('id > 25'), bad_before)

    def test_02_bad_rows_are_ignored_not_counted_as_overdue(self):
        baseline = self.client.get('/api/stats').json['kpis']
        self._insert_bad_rows()
        after = self.client.get('/api/stats').json['kpis']
        # Rows without a usable deadline are neither overdue nor upcoming.
        self.assertEqual(after['overdue_approvals'], baseline['overdue_approvals'])
        self.assertEqual(after['upcoming_deadlines'], baseline['upcoming_deadlines'])
        self.assertGreater(after['total_approvals'], baseline['total_approvals'])

    def test_03_valid_results_unchanged_by_bad_rows(self):
        before = self.client.get('/api/deadlines').json
        bad_ids = set(self._insert_bad_rows())
        after = self.client.get('/api/deadlines').json

        def ids(section):
            return [r['id'] for r in section if r['id'] not in bad_ids]

        for key in before:
            if isinstance(before[key], list) and before[key] and isinstance(before[key][0], dict) and 'id' in before[key][0]:
                self.assertEqual(ids(after[key]), [r['id'] for r in before[key]], f'section {key} changed')

    def test_04_write_validation(self):
        # Empty and missing optional dates are accepted and stored as NULL (not '').
        created = self._new_approval(submission_date='', official_deadline=None, validity_expiry_date='  ',
                                     expected_approval_date='', renewal_due_date='')
        row = self._snapshot(f"id = {created['id']}")[0]
        conn = _db()
        stored = conn.execute('SELECT submission_date, official_deadline, validity_expiry_date, '
                              'expected_approval_date, renewal_due_date FROM approvals WHERE id=?',
                              (created['id'],)).fetchone()
        conn.close()
        self.assertEqual(tuple(stored), (None, None, None, None, None))
        self.assertEqual(self.client.get('/api/stats').status_code, 200)
        self.assertEqual(self.client.get('/api/deadlines').status_code, 200)

        # A valid date is stored as given.
        ok = self._new_approval(official_deadline='2026-12-31')
        conn = _db()
        self.assertEqual(conn.execute('SELECT official_deadline FROM approvals WHERE id=?', (ok['id'],)).fetchone()[0], '2026-12-31')
        conn.close()

        # Malformed dates are rejected with 400 and nothing is written.
        count_before = len(self._snapshot())
        for bad in ('garbage', '2026-13-45', '31/12/2026', 12345):
            res = self.client.post('/api/approvals', json={'project_id': 1, 'authority_id': 1,
                                                           'approval_type': 'X', 'official_deadline': bad})
            self.assertEqual(res.status_code, 400, bad)
        self.assertEqual(len(self._snapshot()), count_before)

        # PUT: invalid -> 400 and unchanged; empty -> unchanged; valid -> updated.
        target = self._snapshot('id = 1')
        self.assertEqual(self.client.put('/api/approvals/1', json={'official_deadline': 'nope'}).status_code, 400)
        self.assertEqual(self._snapshot('id = 1'), target)
        self.assertEqual(self.client.put('/api/approvals/1', json={'official_deadline': ''}).status_code, 200)
        conn = _db()
        self.assertEqual(conn.execute('SELECT official_deadline FROM approvals WHERE id=1').fetchone()[0], target[0][target_index('official_deadline')])
        conn.close()
        self.assertEqual(self.client.put('/api/approvals/1', json={'official_deadline': '2027-01-15'}).status_code, 200)
        conn = _db()
        self.assertEqual(conn.execute('SELECT official_deadline FROM approvals WHERE id=1').fetchone()[0], '2027-01-15')
        conn.close()

        # Status change with a malformed date is rejected before anything is written.
        before = self._snapshot('id = 2')
        res = self.client.patch('/api/approvals/2/status', json={'new_status': 'Under Review', 'official_deadline': 'bad'})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self._snapshot('id = 2'), before)

        # Verified deadline: malformed date rejected.
        res = self.client.post('/api/deadlines/verify', json={'approval_id': 2, 'statutory_act_reference': 'Act 1',
                                                              'verified_deadline_date': 'tomorrow'})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self._snapshot('id = 2'), before)

    # -- approval codes ---------------------------------------------------------
    def test_05_codes_match_ids_and_are_sequential(self):
        first = self._new_approval()
        second = self._new_approval()
        self.assertEqual(first['id'], 26)
        self.assertEqual(second['id'], 27)
        self.assertEqual(first['approval_code'], 'LGL-2026-026')
        self.assertEqual(second['approval_code'], 'LGL-2026-027')
        conn = _db()
        for new in (first, second):
            self.assertEqual(conn.execute('SELECT approval_code FROM approvals WHERE id=?', (new['id'],)).fetchone()[0],
                             new['approval_code'])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM approvals WHERE approval_code LIKE 'PENDING-%'").fetchone()[0], 0)
        conn.close()

    def test_06_codes_stay_unique_after_deletions(self):
        # Deleting the newest approval must not cause its code to be reused.
        self.assertEqual(self.client.delete('/api/approvals/25').status_code, 200)
        a = self._new_approval()
        self.assertEqual((a['id'], a['approval_code']), (26, 'LGL-2026-026'))
        # Deleting a middle record and then the latest one must not cause a clash either.
        self.assertEqual(self.client.delete('/api/approvals/10').status_code, 200)
        self.assertEqual(self.client.delete(f"/api/approvals/{a['id']}").status_code, 200)
        b = self._new_approval()
        c = self._new_approval()
        self.assertEqual((b['id'], b['approval_code']), (27, 'LGL-2026-027'))
        self.assertEqual((c['id'], c['approval_code']), (28, 'LGL-2026-028'))
        conn = _db()
        codes = [r[0] for r in conn.execute('SELECT approval_code FROM approvals')]
        conn.close()
        self.assertEqual(len(codes), len(set(codes)))

    def test_07_activity_log_and_notification_use_final_code(self):
        new = self._new_approval(assigned_to_id=3)
        conn = _db()
        log = conn.execute("SELECT details FROM activity_logs WHERE approval_id=? AND action_type='RECORD_CREATED'",
                           (new['id'],)).fetchone()
        note = conn.execute('SELECT title, message FROM notifications WHERE approval_id=?', (new['id'],)).fetchone()
        conn.close()
        self.assertIn(new['approval_code'], log['details'])
        self.assertIn(new['approval_code'], note['title'])
        self.assertIn(new['approval_code'], note['message'])
        self.assertNotIn('PENDING-', log['details'])

    def test_08_failed_create_leaves_no_row(self):
        count_before = len(self._snapshot())
        res = self.client.post('/api/approvals', json={'project_id': 1, 'authority_id': 999, 'approval_type': 'X'})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(len(self._snapshot()), count_before)


def target_index(column):
    conn = _db()
    names = [r[1] for r in conn.execute('PRAGMA table_info(approvals)')]
    conn.close()
    return names.index(column)


if __name__ == '__main__':
    unittest.main(verbosity=2)
