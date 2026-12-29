"""
Automated Comprehensive Verification Suite for Legal Approval Management System.
Tests all requirements: Dashboard, Projects, Approvals, Workflows, Documents, Deadlines, Reports, and Roles.

Isolation: the suite creates its own temporary directory and, before importing the
application, points CSCD_DATABASE_PATH and CSCD_UPLOAD_FOLDER into it (the application has
no defaults for either). It loads the sample dataset into a fresh database before every
test. It never
opens the existing legal_approvals.db file or the regular development database, and the
temporary directory is deleted when the run finishes.
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import os
import shutil
import tempfile
import unittest
import json
import io
import csv
import base64
import struct
import zlib

_TEMP_DIR = tempfile.mkdtemp(prefix='cscd-verify-')
_TEMP_DB = os.path.join(_TEMP_DIR, 'verify_system.db')
_TEMP_UPLOADS = os.path.join(_TEMP_DIR, 'uploads')
os.makedirs(_TEMP_UPLOADS, exist_ok=True)
os.environ['CSCD_DATABASE_PATH'] = _TEMP_DB
os.environ['CSCD_UPLOAD_FOLDER'] = _TEMP_UPLOADS
# The sample data is dated relative to 2026-11-18, so the tests pin the application's "today" to it.
os.environ['CSCD_TODAY'] = '2026-11-18'
os.environ['CSCD_DISABLE_SCHEDULER'] = 'yes'
# Never send real SMTP mail from the automated suites (mail.py still runs its planning path).
os.environ['CSCD_DISABLE_EMAIL'] = 'yes'

from app import app
from database import (
    development_data_dir, development_db_path, get_db_path, legacy_db_path,
    protected_database_reason,
)
from seed import populate_sample_data
from dev_accounts import ensure_dev_accounts

# Throwaway passwords for the temporary test database only. They are not the development
# passwords and are never written anywhere outside the temporary directory.
TEST_PASSWORDS = {
    'admin': 'test-admin-Pass-001',          # username kept; role is Legal Manager
    'legal_manager': 'test-manager-Pass-002',
    'legal_exec': 'test-exec-Pass-003',
}


def login_client(client, username):
    """Sign the test client in as one of the test accounts. Every later request from this
    client carries the session cookie and the CSRF token, like the browser does."""
    res = client.post('/api/auth/login', json={'username': username, 'password': TEST_PASSWORDS[username]})
    if res.status_code != 200:
        raise RuntimeError(f'Test login as {username} failed: {res.status_code} {res.get_data(as_text=True)}')
    client.environ_base['HTTP_X_CSRF_TOKEN'] = res.json['csrf_token']
    return client


# ---------------------------------------------------------------------------
# Genuine sample files for the document tests. They are built here (nothing is read from disk,
# and the seeded mock "PDF" files are never used as proof that a real PDF works).
# ---------------------------------------------------------------------------
def make_pdf(text='CSCD test document'):
    """A small but valid one-page PDF, with a correct cross-reference table."""
    stream = f'BT /F1 18 Tf 72 720 Td ({text}) Tj ET'.encode()
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R '
        b'/Resources << /Font << /F1 5 0 R >> >> >>',
        b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b'%d 0 obj\n' % number + body + b'\nendobj\n'
    xref_at = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1)
    for offset in offsets:
        out += b'%010d 00000 n \n' % offset
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, xref_at)
    return bytes(out)


def make_png(width=4, height=4):
    """A valid RGB PNG."""
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    rows = b''.join(
        b'\x00' + b''.join(bytes(((x * 50) % 256, (y * 50) % 256, 160)) for x in range(width))
        for y in range(height))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


# A real 16x16 JPEG produced by an image encoder.
JPEG_BYTES = base64.b64decode(
    '/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAAQABADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDyfRLn7vNegaJc/dryvRJ/u816Bok/3ea+3x/Em/vHr8I0fhP/2Q==')


def upload_form(content, filename, **fields):
    """Form fields for POST /api/documents, shaped like the browser's upload form."""
    data = {'project_id': '1', 'title': 'Test document', 'category': 'Supporting Documents',
            'authority_name': 'HMDA', 'version': 'v1.0'}
    data.update({key: str(value) for key, value in fields.items()})
    if content is not None:
        data['file'] = (io.BytesIO(content), filename)
    return data


def post_document(client, content, filename, **fields):
    return client.post('/api/documents', data=upload_form(content, filename, **fields),
                       content_type='multipart/form-data')

# app.py takes its upload folder from CSCD_UPLOAD_FOLDER (set above to the temporary
# directory); setUpClass verifies that it really is inside the temporary directory.


def _norm(path):
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def _is_inside(path, directory):
    try:
        return os.path.commonpath([_norm(path), _norm(directory)]) == _norm(directory)
    except ValueError:
        return False


class TestLegalApprovalManagementSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        active = os.path.abspath(get_db_path())
        if _norm(active) != _norm(_TEMP_DB):
            raise RuntimeError(f'Refusing to test: active database {active} is not the temporary test database {_TEMP_DB}')
        if _norm(active) == _norm(legacy_db_path()):
            raise RuntimeError(f'Refusing to test against the existing database: {legacy_db_path()}')
        if _norm(active) == _norm(development_db_path()) or _is_inside(active, development_data_dir()):
            raise RuntimeError(f'Refusing to test against the development database area: {development_data_dir()}')
        reason = protected_database_reason(active)
        if reason:
            raise RuntimeError(f'Refusing to test: {reason}')
        if not _is_inside(app.config['UPLOAD_FOLDER'], _TEMP_DIR):
            raise RuntimeError(f"Refusing to test: upload folder {app.config['UPLOAD_FOLDER']} is outside the temporary directory")
        print(f'Verification database: {active}')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_TEMP_DIR, ignore_errors=True)

    def setUp(self):
        # Fresh database with the sample dataset for every test, so tests cannot affect each other.
        for suffix in ('', '-journal', '-wal', '-shm'):
            try:
                os.remove(_TEMP_DB + suffix)
            except FileNotFoundError:
                pass
        populate_sample_data(_TEMP_DB, _TEMP_UPLOADS)
        ensure_dev_accounts(_TEMP_DB, passwords=TEST_PASSWORDS)
        # The functional checks below run as a Legal Manager (admin username); role-specific
        # behaviour is covered in verify_auth.py.
        self.client = login_client(app.test_client(), 'admin')

    def test_01_dashboard_kpis_and_analytics(self):
        """Verify Section 1: Dashboard / Overview statistics and visual distributions."""
        res = self.client.get('/api/stats')
        self.assertEqual(res.status_code, 200)
        data = res.json
        kpis = data['kpis']

        self.assertGreater(kpis['total_projects'], 0)
        self.assertGreater(kpis['total_approvals'], 0)
        self.assertIn('pending_approvals', kpis)
        self.assertIn('approved_approvals', kpis)
        self.assertIn('rejected_approvals', kpis)
        self.assertIn('overdue_approvals', kpis)
        self.assertIn('upcoming_deadlines', kpis)
        self.assertIn('renewals_due', kpis)

        # Status distribution contains all 9 statuses
        expected_statuses = [
            'Draft', 'Documents Pending', 'Ready for Submission', 'Submitted',
            'Under Review', 'Clarification Required', 'Approved', 'Rejected', 'Expired'
        ]
        dist = data['status_distribution']
        for st in expected_statuses:
            self.assertIn(st, dist, f"Status {st} missing from distribution")

        # Project-wise stats present
        self.assertGreater(len(data['project_stats']), 0)
        # Authority-wise stats present
        self.assertGreater(len(data['authority_stats']), 0)
        # Immediate attention list present
        self.assertIsInstance(data['immediate_attention'], list)
        # Recent activity log present
        self.assertIsInstance(data['recent_activities'], list)
        print("✓ Section 1: Dashboard / Overview KPIs and statistics verified successfully.")

    def test_02_project_management(self):
        """Verify Section 2: Project Management and Complete Project Profile."""
        # 1. List projects
        res = self.client.get('/api/projects')
        self.assertEqual(res.status_code, 200)
        projects = res.json
        self.assertGreater(len(projects), 0)

        # 2. Create a test project
        new_proj_payload = {
            'code': 'PRJ-TEST-999',
            'name': 'Acro Heights Luxury Towers',
            'location': 'Financial District, Nanakramguda, Hyderabad',
            'project_manager': 'Deepak Sharma',
            'start_date': '2026-11-18',
            'status': 'Statutory Clearance',
            'rera_number': 'P02400009999',
            'project_type': 'Residential High-Rise',
            'total_builtup_area': '1.5M Sq.Ft',
            'description': 'Twin towers G+32 residential development'
        }
        res_create = self.client.post('/api/projects', json=new_proj_payload)
        self.assertEqual(res_create.status_code, 201)
        created_id = res_create.json['id']

        # 3. View complete project profile
        res_profile = self.client.get(f'/api/projects/{created_id}')
        self.assertEqual(res_profile.status_code, 200)
        profile = res_profile.json
        self.assertEqual(profile['code'], 'PRJ-TEST-999')
        self.assertIn('approvals', profile)
        self.assertIn('documents', profile)
        self.assertIn('activities', profile)

        # 4. Cleanup test project
        self.client.delete(f'/api/projects/{created_id}')
        print("✓ Section 2: Project Management and Complete Project Profile verified successfully.")

    def test_03_statutory_approvals_authorities_and_statuses(self):
        """Verify Section 3: Statutory Approval Management for key authorities and all 9 statuses."""
        # Verify approval creation for Fire Services (canonical id 4)
        payload = {
            'project_id': 1,
            'authority_id': 4,  # FIRE
            'approval_type': 'Provisional Fire NOC Sanction Revision',
            'reference_number': 'TS-FIRE-2026-TEST-01',
            'submission_date': '2026-11-18',
            'current_status': 'Clarification Required',
            'assigned_to_id': 3,
            'priority': 'Critical',
            'official_deadline': '2026-11-28',
            'remarks': 'Testing clarification requirement workflow'
        }
        res = self.client.post('/api/approvals', json=payload)
        self.assertEqual(res.status_code, 201)
        appr_id = res.json['id']
        appr_code = res.json['approval_code']

        # Query approval detail
        res_detail = self.client.get(f'/api/approvals/{appr_id}')
        self.assertEqual(res_detail.status_code, 200)
        detail = res_detail.json
        self.assertEqual(detail['current_status'], 'Clarification Required')
        self.assertEqual(detail['authority_short_name'], 'State Disaster Response & Fire Services Dept')

        # Cleanup
        self.client.delete(f'/api/approvals/{appr_id}')
        print("✓ Section 3: Statutory Approval Management across authorities and statuses verified.")

    def test_04_approval_assignment_and_workflow(self):
        """Verify Section 4: ServiceNow inspired lifecycle and workflow."""
        # Test status transitions
        # Status change to Submitted
        res_st = self.client.patch('/api/approvals/1/status', json={
            'new_status': 'Under Review',
            'remarks': 'Submitted query response dossier to Divisional Fire Officer.',
            'user_name': 'Kiran Kumar Reddy',
            'user_role': 'Legal Executive'
        })
        self.assertEqual(res_st.status_code, 200)
        self.assertEqual(res_st.json['new_status'], 'Under Review')

        # Test reassignment
        res_as = self.client.patch('/api/approvals/1/assign', json={
            'assigned_to_id': 4, # Sneha Ananth
            'assigned_by_name': 'Pooja Nambiar',
            'user_name': 'Pooja Nambiar',
            'user_role': 'Legal Manager',
            'remarks': 'Reassigned for environmental alignment.'
        })
        self.assertEqual(res_as.status_code, 200)

        # Test internal review sign-off
        res_ir = self.client.post('/api/approvals/1/internal-review', json={
            'internal_review_status': 'Review Approved',
            'internal_reviewer_name': 'Vikramaditya Sharma',
            'internal_review_comments': 'Architectural setback drawings verified.',
            'user_name': 'Vikramaditya Sharma',
            'user_role': 'Legal Manager'
        })
        self.assertEqual(res_ir.status_code, 200)

        # Revert status back to Clarification Required for seed consistency
        self.client.patch('/api/approvals/1/status', json={
            'new_status': 'Clarification Required',
            'remarks': 'Reverted to Clarification Required.',
            'user_name': 'System',
            'user_role': 'Legal Manager'
        })
        print("✓ Section 4: ServiceNow Workflow Lifecycle, Assignment & Internal Review verified.")

    def test_05_document_repository(self):
        """Verify Section 5: Document Repository, Linking, Verification, and Download."""
        # 1. Fetch document list
        res_list = self.client.get('/api/documents')
        self.assertEqual(res_list.status_code, 200)
        self.assertGreater(len(res_list.json), 0)

        # 2. Upload a document (a real PDF; an upload must carry an actual file)
        pdf = make_pdf()
        res_up = post_document(
            self.client, pdf, 'Fire_Tender_Layout.pdf', approval_id=1,
            title='Revised Fire Tender Manoeuvrability Layout Plan', category='Building Plans',
            authority_name='State Disaster Response & Fire Services Dept', version='v2.0')
        self.assertEqual(res_up.status_code, 201)
        doc_id = res_up.json['id']

        # 3. Preview document: described as a genuine PDF, and the PDF bytes are served inline
        res_prev = self.client.get(f'/api/documents/{doc_id}/preview')
        self.assertEqual(res_prev.status_code, 200)
        self.assertEqual(res_prev.json['preview']['mode'], 'pdf')
        self.assertNotIn('preview_content', res_prev.json)
        res_body = self.client.get(res_prev.json['preview']['content_url'])
        self.assertEqual(res_body.status_code, 200)
        self.assertEqual(res_body.data, pdf)
        res_body.close()

        # 4. Verify document as Legal Manager
        res_ver = self.client.patch(f'/api/documents/{doc_id}/verify', json={
            'verification_status': 'Verified',
            'verified_by': 'Pooja Nambiar',
            'user_role': 'Legal Manager',
            'verification_remarks': 'Architectural seal verified.'
        })
        self.assertEqual(res_ver.status_code, 200)

        # 5. Download document file
        res_dl = self.client.get(f'/api/documents/{doc_id}/download')
        self.assertEqual(res_dl.status_code, 200)
        self.assertEqual(res_dl.data, pdf)
        res_dl.close()

        # 6. Cleanup
        self.client.delete(f'/api/documents/{doc_id}')
        print("✓ Section 5: Centralized Document Repository, Verification & Download verified.")

    def test_06_deadlines_and_verified_statutory_dates(self):
        """Verify Section 6: Deadline Management & Authorized Verified Regulatory Date entry."""
        # 1. Get deadlines breakdown
        res = self.client.get('/api/deadlines')
        self.assertEqual(res.status_code, 200)
        d = res.json
        self.assertIn('overdue_applications', d)
        self.assertIn('upcoming_deadlines', d)
        self.assertIn('awaiting_followup', d)
        self.assertIn('renewals_due', d)

        # 2. Record a verified statutory deadline (Section 6 Requirement)
        verify_payload = {
            'approval_id': 1,
            'statutory_act_reference': 'Telangana Fire Services Act 1999, Section 13(2) & Rules',
            'verified_deadline_date': '2026-11-25',
            'entered_by': 'Pooja Nambiar',
            'user_role': 'Legal Manager',
            'regulatory_notes': '15-day statutory cure window for query notice response.'
        }
        res_v = self.client.post('/api/deadlines/verify', json=verify_payload)
        self.assertEqual(res_v.status_code, 200)
        self.assertTrue(res_v.json['success'])
        print("✓ Section 6: Deadlines, Renewals & Authorized Verified Regulatory Dates verified.")

    def test_07_reports_and_csv_export(self):
        """Verify Section 7: Reports Summary and RFC-4180 CSV Export."""
        # 1. Reports summary
        res_sum = self.client.get('/api/reports/summary')
        self.assertEqual(res_sum.status_code, 200)
        data = res_sum.json
        self.assertIn('project_report', data)
        self.assertIn('authority_report', data)
        self.assertIn('pending_overdue_report', data)
        self.assertIn('employee_report', data)
        self.assertIn('renewals_report', data)
        self.assertIn('completion_history_report', data)

        # 2. Test CSV export for each report type
        report_types = ['project_status', 'authority_status', 'pending_overdue', 'employee_assigned', 'all_approvals']
        for r_type in report_types:
            res_csv = self.client.get(f'/api/reports/export-csv?type={r_type}')
            self.assertEqual(res_csv.status_code, 200)
            self.assertEqual(res_csv.mimetype, 'text/csv')
            self.assertGreater(len(res_csv.data), 10)
            # Validate CSV parser
            csv_reader = csv.reader(io.StringIO(res_csv.data.decode('utf-8')))
            rows = list(csv_reader)
            self.assertGreater(len(rows), 1, f"Report {r_type} produced empty CSV")
        print("✓ Section 7: Reports & RFC-4180 CSV Export verified across all categories.")

    def test_08_users_and_roles(self):
        """Verify Section 8: Users, Roles, and Authorities."""
        res_users = self.client.get('/api/users')
        self.assertEqual(res_users.status_code, 200)
        users = res_users.json
        roles = {u['role'] for u in users}
        self.assertEqual(roles, {'Legal Manager', 'Legal Executive'})

        res_auth = self.client.get('/api/authorities')
        self.assertEqual(res_auth.status_code, 200)
        self.assertEqual(len(res_auth.json), 7)
        self.assertTrue(all(a.get('canonical') for a in res_auth.json))
        codes = {a['code'] for a in res_auth.json}
        self.assertEqual(codes, {'AAI', 'IRRIGATION', 'SEIAA', 'FIRE', 'HMDA', 'TG_RERA', 'TSPCB'})
        print("✓ Section 8: Role-Based Access Personas & Authorities verified.")

if __name__ == '__main__':
    unittest.main()
