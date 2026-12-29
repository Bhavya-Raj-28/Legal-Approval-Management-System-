"""
Boundary check: every approval with a submission deadline, renewal due date or validity expiry
lands in the right Deadlines / Renewal Tracker bucket, and the dashboard counts agree.

Today is fixed (CSCD_TODAY). Isolated temporary database only.
"""
import _bootstrap  # noqa: F401
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta

_TEMP_DIR = tempfile.mkdtemp(prefix='cscd-verify-buckets-')
_TEMP_DB = os.path.join(_TEMP_DIR, 'buckets.db')
_TEMP_UPLOADS = os.path.join(_TEMP_DIR, 'uploads')
os.makedirs(_TEMP_UPLOADS, exist_ok=True)
os.environ['CSCD_DATABASE_PATH'] = _TEMP_DB
os.environ['CSCD_UPLOAD_FOLDER'] = _TEMP_UPLOADS
os.environ['CSCD_TODAY'] = '2026-11-18'
os.environ['CSCD_DISABLE_SCHEDULER'] = 'yes'
os.environ['CSCD_DISABLE_EMAIL'] = 'yes'

from seed import populate_sample_data
from dev_accounts import ensure_dev_accounts

PASSWORDS = {'admin': 'test-admin-Pass-001', 'legal_manager': 'test-manager-Pass-002',
             'legal_exec': 'test-exec-Pass-003'}
TODAY = date(2026, 11, 18)


def d(offset):
    return (TODAY + timedelta(days=offset)).isoformat()


# (label, status, fields, expected submission bucket, expected renewal bucket)
CASES = [
    # Submission deadline (only unfiled stages count; due today is "due soon", not delayed).
    ('sub_late_1',    'Ready for Submission', {'official_deadline': d(-1)},  'delayed',  None),
    ('sub_today',     'Documents Pending',    {'official_deadline': d(0)},   'due_soon', None),
    ('sub_30',        'Draft',                {'official_deadline': d(30)},  'due_soon', None),
    ('sub_31',        'Ready for Submission', {'official_deadline': d(31)},  None,       None),
    # A submission date typed on a still-unfiled approval is not a filing: the status decides.
    ('sub_dated_unfiled', 'Ready for Submission', {'official_deadline': d(-3), 'submission_date': d(-4)}, 'delayed', None),
    ('sub_submitted', 'Submitted',            {'official_deadline': d(-5), 'submission_date': d(-2)}, None, None),
    # Renewal tracker (Approved with renewal tracking, or Expired).
    ('ren_late_1',    'Approved', {'renewal_required': 1, 'renewal_due_date': d(-1), 'validity_expiry_date': d(40)}, None, 'overdue'),
    ('ren_today',     'Approved', {'renewal_required': 1, 'renewal_due_date': d(0),  'validity_expiry_date': d(60)}, None, 'due_soon'),
    ('ren_30',        'Approved', {'renewal_required': 1, 'renewal_due_date': d(30), 'validity_expiry_date': d(120)}, None, 'due_soon'),
    ('ren_31',        'Approved', {'renewal_required': 1, 'renewal_due_date': d(31), 'validity_expiry_date': d(120)}, None, 'upcoming'),
    ('ren_90',        'Approved', {'renewal_required': 1, 'renewal_due_date': d(90), 'validity_expiry_date': d(200)}, None, 'upcoming'),
    ('ren_91',        'Approved', {'renewal_required': 1, 'renewal_due_date': d(91), 'validity_expiry_date': d(200)}, None, None),
    ('ren_validity',  'Approved', {'renewal_required': 1, 'validity_expiry_date': d(20)}, None, 'due_soon'),
    ('ren_untracked', 'Approved', {'renewal_required': 0, 'validity_expiry_date': d(20)}, None, None),
    ('ren_expired',   'Expired',  {'validity_expiry_date': d(-10)}, None, 'expired'),
]
SUB_KEYS = {'delayed': 'overdue_applications', 'due_soon': 'upcoming_deadlines'}
REN_KEYS = ('overdue', 'due_soon', 'upcoming', 'expired')


class DeadlineBucketCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        populate_sample_data(_TEMP_DB, _TEMP_UPLOADS)
        ensure_dev_accounts(_TEMP_DB, passwords=PASSWORDS)
        conn = sqlite3.connect(_TEMP_DB)
        conn.row_factory = sqlite3.Row
        try:
            ids = [r['id'] for r in conn.execute("SELECT id FROM approvals ORDER BY id").fetchall()]
            assert len(ids) >= len(CASES), 'seed has too few approvals for the fixture'
            hyd_project = conn.execute(
                "SELECT p.id FROM projects p JOIN locations l ON l.id = p.location_id "
                "WHERE l.city_group = 'HYDERABAD' ORDER BY p.id LIMIT 1").fetchone()['id']
            conn.execute("DELETE FROM renewals")
            # Everything else is neutral: no dates, nothing to track.
            conn.execute("UPDATE approvals SET current_status = 'Draft', official_deadline = NULL, "
                         "submission_date = NULL, renewal_required = 0, renewal_due_date = NULL, "
                         "validity_expiry_date = NULL")
            cls.ids = {}
            for (label, status, fields, _s, _r), aid in zip(CASES, ids):
                cols = ', '.join(f"{k} = ?" for k in fields)
                conn.execute(f"UPDATE approvals SET current_status = ?, project_id = ?, {cols} WHERE id = ?",
                             (status, hyd_project, *fields.values(), aid))
                cls.ids[label] = aid
            conn.execute("INSERT OR REPLACE INTO system_state (key, value) VALUES ('maintenance_date', ?)",
                         (TODAY.isoformat(),))
            conn.commit()
        finally:
            conn.close()
        from app import app
        cls.client = app.test_client()
        res = cls.client.post('/api/auth/login', json={'username': 'admin', 'password': PASSWORDS['admin']})
        assert res.status_code == 200, res.get_data(as_text=True)
        cls.client.environ_base['HTTP_X_CSRF_TOKEN'] = res.json['csrf_token']
        cls.deadlines = cls.client.get('/api/deadlines').json
        cls.stats = cls.client.get('/api/stats').json

    def _bucket_ids(self, items):
        return {i['id'] for i in items}

    def test_01_submission_buckets(self):
        for label, _status, _f, sub, _r in CASES:
            aid = self.ids[label]
            with self.subTest(label=label):
                for bucket, key in SUB_KEYS.items():
                    present = aid in self._bucket_ids(self.deadlines[key])
                    self.assertEqual(present, sub == bucket, f'{label} in {key}: {present}')

    def test_02_renewal_buckets(self):
        tracker = self.deadlines['renewal_tracker']
        for label, _status, _f, _s, ren in CASES:
            aid = self.ids[label]
            with self.subTest(label=label):
                for key in REN_KEYS:
                    present = aid in self._bucket_ids(tracker[key])
                    self.assertEqual(present, ren == key, f'{label} in renewal {key}: {present}')

    def test_03_dashboard_counts_match_the_deadlines_page(self):
        kpis, summary = self.stats['kpis'], self.deadlines['summary']
        self.assertEqual(kpis['overdue_approvals'], summary['total_overdue'])
        self.assertEqual(kpis['upcoming_deadlines'], summary['total_upcoming'])
        self.assertEqual(kpis['renewal_overdue'], summary['renewal_overdue'])
        self.assertEqual(kpis['renewal_due_soon'], summary['renewal_due_soon'])
        self.assertEqual(kpis['renewal_upcoming'], summary['renewal_upcoming'])
        self.assertEqual(kpis['expired_certificates'], summary['expired_certificates'])
        self.assertEqual(kpis['renewals_due'], summary['total_renewals_due'])

    def test_04_single_project_counts_use_the_same_rules(self):
        conn = sqlite3.connect(_TEMP_DB)
        try:
            pid = conn.execute("SELECT project_id FROM approvals WHERE id = ?", (self.ids['sub_late_1'],)).fetchone()[0]
        finally:
            conn.close()
        kpis = self.client.get(f'/api/stats?project_id={pid}').json['kpis']
        in_project = lambda items: len([i for i in items if i['project_id'] == pid])
        tracker = self.deadlines['renewal_tracker']
        self.assertEqual(kpis['overdue_approvals'], in_project(self.deadlines['overdue_applications']))
        self.assertEqual(kpis['upcoming_deadlines'], in_project(self.deadlines['upcoming_deadlines']))
        self.assertEqual(kpis['renewal_due_soon'], in_project(tracker['due_soon']))
        self.assertEqual(kpis['expired_certificates'], in_project(tracker['expired']))
        self.assertEqual(kpis['total_projects'], 1)
        self.assertGreater(kpis['renewal_due_soon'], 0)


if __name__ == '__main__':
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(_TEMP_DIR, ignore_errors=True)
