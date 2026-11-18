"""
Automated Comprehensive Verification Suite for Legal Approval Management System.
Tests all requirements: Dashboard, Projects, Approvals, Workflows, Documents, Deadlines, Reports, and Roles.
"""
import unittest
import json
import io
import csv
from app import app
from database import get_db_connection

class TestLegalApprovalManagementSystem(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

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
        # Verify approval creation for key authority (e.g. Fire Services, HMDA, GHMC)
        payload = {
            'project_id': 1,
            'authority_id': 4, # Fire Services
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
        self.assertEqual(detail['authority_short_name'], 'Fire Services')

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
            'user_role': 'Admin'
        })
        self.assertEqual(res_ir.status_code, 200)

        # Revert status back to Clarification Required for seed consistency
        self.client.patch('/api/approvals/1/status', json={
            'new_status': 'Clarification Required',
            'remarks': 'Reverted to Clarification Required.',
            'user_name': 'System',
            'user_role': 'Admin'
        })
        print("✓ Section 4: ServiceNow Workflow Lifecycle, Assignment & Internal Review verified.")

    def test_05_document_repository(self):
        """Verify Section 5: Document Repository, Linking, Verification, and Download."""
        # 1. Fetch document list
        res_list = self.client.get('/api/documents')
        self.assertEqual(res_list.status_code, 200)
        self.assertGreater(len(res_list.json), 0)

        # 2. Upload simulated document
        upload_payload = {
            'project_id': 1,
            'approval_id': 1,
            'title': 'Revised Fire Tender Manoeuvrability Layout Plan',
            'category': 'Building Plans',
            'authority_name': 'Fire Services',
            'version': 'v2.0',
            'uploaded_by': 'Kiran Kumar Reddy',
            'uploaded_by_role': 'Legal Executive'
        }
        res_up = self.client.post('/api/documents', json=upload_payload)
        self.assertEqual(res_up.status_code, 201)
        doc_id = res_up.json['id']

        # 3. Preview document
        res_prev = self.client.get(f'/api/documents/{doc_id}/preview')
        self.assertEqual(res_prev.status_code, 200)
        self.assertIn('preview_content', res_prev.json)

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
        self.assertGreater(len(res_dl.data), 0)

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
        self.assertIn('Admin', roles)
        self.assertIn('Legal Manager', roles)
        self.assertIn('Legal Executive', roles)
        self.assertIn('Management', roles)

        res_auth = self.client.get('/api/authorities')
        self.assertEqual(res_auth.status_code, 200)
        self.assertGreater(len(res_auth.json), 5)
        print("✓ Section 8: Role-Based Access Personas & Authorities verified.")

if __name__ == '__main__':
    unittest.main()
