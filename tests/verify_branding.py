"""
Tests for the My Home Group branding and the demo data.

Isolated exactly like the other suites: importing verify_system creates a temporary directory and points
CSCD_DATABASE_PATH / CSCD_UPLOAD_FOLDER into it before the application is imported. Every database test
starts from a freshly seeded temporary database. The original database, the development database and the
real uploads folder are never opened.

Run:  python verify_branding.py
"""
import _bootstrap  # noqa: F401  (server + tests on sys.path)
import os
import re
import tempfile
import unittest

import verify_system as vs  # noqa: F401  (must be imported first: it isolates the database)
from verify_workflow import WorkflowCase

import seed

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
CLIENT = os.path.join(ROOT, 'client')
SERVER = os.path.join(ROOT, 'server')
PROJECT_NAMES = ['My Home Avatar', 'My Home Bhooja', 'My Home Tridasa', 'My Home Krishe', 'My Home Ankura', 'My Home Mangala']
OLD_BRANDING = ('Pride Infra', 'PRIDE INFRA', 'Pride Skyview', 'Skyview Residences', 'Horizon Cyber Park',
                'Emerald Meadows', 'Lakefront Business', 'Serene Valley', 'prideinfra')


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as handle:
        return handle.read()


class TestBrandingInSource(unittest.TestCase):
    FILES = (
        ('client', 'static', 'js', 'app.js'),
        ('client', 'static', 'css', 'style.css'),
        ('client', 'templates', 'index.html'),
        ('server', 'seed.py'),
        ('server', 'dev_accounts.py'),
        ('run_app.bat',),
    )

    def test_01_no_pride_branding_or_fictional_project_names_remain(self):
        for parts in self.FILES:
            text = read(*parts)
            if parts == ('server', 'seed.py'):
                # the one place the old names may appear: the list used to recognise (and refresh) old sample files
                text = re.sub(r"_OLD_SAMPLE_MARKERS = \(.*?\)\n", '', text, flags=re.S)
            for old in OLD_BRANDING:
                self.assertNotIn(old, text, f'{old!r} still appears in {os.path.join(*parts)}')

    def test_02_the_page_is_titled_for_my_home_group_and_defines_the_red_theme(self):
        html = read('client', 'templates', 'index.html')
        self.assertIn('<title>Legal Approval Management System | My Home Group</title>', html)
        self.assertIn('#e61a23', html)
        self.assertIn('brand: {', html)
        self.assertNotIn('navy', html)
        self.assertNotIn('navy', read('client', 'static', 'css', 'style.css'))
        self.assertNotIn('navy-', read('client', 'static', 'js', 'app.js'))
        self.assertIn('--brand-600: #e61a23', read('client', 'static', 'css', 'style.css'))

    def test_03_the_official_logo_file_is_used_with_a_text_fallback(self):
        logo = os.path.join(CLIENT, 'static', 'img', 'my-home-group-logo.png')
        self.assertTrue(os.path.exists(logo), 'official logo file is missing')
        with open(logo, 'rb') as handle:
            self.assertEqual(handle.read(8), b'\x89PNG\r\n\x1a\n')
        src = read('client', 'static', 'js', 'app.js')
        self.assertIn("const BRAND_LOGO_SRC = '/static/img/my-home-group-logo.png'", src)
        self.assertIn('function BrandLogo', src)
        self.assertIn('onError={() => setFailed(true)}', src)         # plain-text fallback if the file cannot load
        self.assertGreaterEqual(src.count('<BrandLogo'), 2)          # sidebar and sign-in page
        self.assertIn("const COMPANY_NAME = 'My Home Group'", src)
        self.assertIn('/static/img/my-home-group-logo.png', read('client', 'templates', 'index.html'))   # favicon
        with vs.app.test_client() as client:
            res = client.get('/static/img/my-home-group-logo.png')
            self.assertEqual((res.status_code, res.mimetype), (200, 'image/png'))
            res.close()
    def test_04_demo_data_labels_are_removed_from_the_ui(self):
        src = read('client', 'static', 'js', 'app.js')
        self.assertNotIn('DEMO_MODE', src)
        self.assertNotIn('data-testid="demo-data-badge"', src)
        self.assertNotIn('data-testid="demo-data-note"', src)
        self.assertNotIn('function DemoDataNote', src)

    def test_05_status_colours_keep_their_meaning(self):
        src = read('client', 'static', 'js', 'app.js')
        for colour in ('emerald', 'amber', 'rose', 'orange'):
            self.assertIn(f'-{colour}-', src, colour)
        self.assertIn("'Submitted': { bg: 'bg-emerald-100 text-emerald-900", src)
        self.assertIn("'Rejected'", src)


class TestDemoSampleDocuments(unittest.TestCase):
    def test_01_every_generated_sample_file_is_marked_as_a_demo_document(self):
        with tempfile.TemporaryDirectory() as folder:
            seed.create_sample_document_files(folder)
            files = os.listdir(folder)
            self.assertEqual(len(files), 6)
            for name in files:
                with open(os.path.join(folder, name), encoding='utf-8') as handle:
                    text = handle.read()
                self.assertTrue(text.startswith('*** DEMO DOCUMENT'), name)
                self.assertIn('NOT AN OFFICIAL RECORD', text.splitlines()[0], name)
                self.assertIn('My Home', text, name)
                for old in OLD_BRANDING + ('HDFC', 'Gachibowli', 'Nanakramguda'):
                    self.assertNotIn(old, text, f'{old!r} in {name}')

    def test_02_only_old_sample_files_are_refreshed_and_nothing_else_is_touched(self):
        with tempfile.TemporaryDirectory() as folder:
            old = os.path.join(folder, 'hmda_layout_sanction_PRJ001.pdf')
            custom = os.path.join(folder, 'fire_noc_provisional_PRJ001.pdf')
            with open(old, 'w', encoding='utf-8') as handle:
                handle.write('Applicant: Pride Infrastructure & Developers Pvt. Ltd.\n')
            with open(custom, 'w', encoding='utf-8') as handle:
                handle.write('A real file that happens to share a sample name.\n')
            seed.create_sample_document_files(folder)
            with open(old, encoding='utf-8') as handle:
                self.assertTrue(handle.read().startswith('*** DEMO DOCUMENT'))
            with open(custom, encoding='utf-8') as handle:
                self.assertEqual(handle.read(), 'A real file that happens to share a sample name.\n')
            # a second run changes nothing
            with open(old, 'rb') as handle:
                before = handle.read()
            seed.create_sample_document_files(folder)
            with open(old, 'rb') as handle:
                self.assertEqual(handle.read(), before)


class TestDemoDatabase(WorkflowCase):
    def test_01_the_projects_are_the_real_my_home_names(self):
        rows = self.rows("SELECT * FROM projects ORDER BY id")
        self.assertEqual([r['name'] for r in rows], PROJECT_NAMES)
        self.assertEqual([r['code'] for r in rows], [f'PRJ-HYD-00{i}' for i in range(1, 7)])
        api = self.admin.get('/api/projects').json
        self.assertEqual(sorted(p['name'] for p in api), sorted(PROJECT_NAMES))

    def test_02_every_project_record_is_marked_as_demo_data(self):
        for row in self.rows("SELECT * FROM projects"):
            self.assertTrue(row['description'].startswith('DEMO DATA'), row['name'])
            self.assertTrue(row['rera_number'].startswith('DEMO-') or row['rera_number'] == 'Pending Application', row['name'])
            self.assertIn('(demo)', row['total_builtup_area'], row['name'])
            self.assertEqual(row['location'], 'Hyderabad, Telangana')

    def test_03_every_sample_approval_reference_is_marked_as_demo(self):
        rows = self.rows("SELECT approval_code, reference_number FROM approvals")
        self.assertEqual(len(rows), 25)
        for row in rows:
            self.assertTrue(row['reference_number'].startswith('DEMO-'), (row['approval_code'], row['reference_number']))
        for row in self.rows("SELECT statutory_act_reference FROM verified_deadlines"):
            self.assertTrue(row['statutory_act_reference'].startswith('DEMO - '))

    def test_04_no_old_branding_is_left_in_any_text_column(self):
        blob = []
        for table, columns in (('projects', 'name, location, description, project_manager'),
                               ('approvals', 'approval_type, remarks, internal_review_comments, reference_number'),
                               ('documents', 'title, verification_remarks'),
                               ('activity_logs', 'details'), ('notifications', 'title, message'),
                               ('users', 'name, email'), ('audit_events', 'summary, project_name')):
            for row in self.rows(f"SELECT {columns} FROM {table}"):
                blob.extend(str(v) for v in tuple(row) if v is not None)
        text = '\n'.join(blob)
        for old in OLD_BRANDING + ('HDFC', 'Gachibowli', 'Horizon', 'Emerald', 'Lakefront', 'Serene'):
            self.assertNotIn(old, text, old)

    def test_05_people_use_the_demo_e_mail_domain(self):
        for row in self.rows("SELECT email FROM users WHERE email IS NOT NULL"):
            self.assertTrue(row['email'].endswith(('@myhomegroup.example', '@cscd.invalid')), row['email'])

    def test_06_notifications_name_the_new_projects(self):
        text = ' '.join(r['message'] for r in self.rows("SELECT message FROM notifications"))
        self.assertIn('My Home Avatar', text)
        self.assertIn('My Home Bhooja', text)
        self.assertIn('My Home Ankura', text)

    def test_07_the_sixth_project_has_no_approvals_and_every_screen_still_loads(self):
        mangala = self.one("SELECT id FROM projects WHERE name = 'My Home Mangala'")['id']
        self.assertEqual(self.count("SELECT COUNT(*) FROM approvals WHERE project_id = ?", (mangala,)), 0)
        profile = self.admin.get(f'/api/projects/{mangala}')
        self.assertEqual(profile.status_code, 200)
        self.assertEqual((profile.json['total_approvals'], profile.json['completion_rate']), (0, 0))
        stats = self.admin.get('/api/stats').json
        self.assertEqual(stats['kpis']['total_projects'], 6)
        self.assertIn('My Home Mangala', [p['name'] for p in stats['project_stats']])
        for url in ('/api/approvals', '/api/documents', '/api/deadlines', '/api/reports/summary', '/api/notifications'):
            self.assertEqual(self.admin.get(url).status_code, 200, url)

    def test_08_sample_data_still_works_end_to_end_with_the_new_names(self):
        # the workflow rules still apply to demo records, including the DEMO- reference prefix
        self.assertEqual(self.manager.patch('/api/approvals/4/status', json={'new_status': 'Approved', 'remarks': 'ok'}).status_code, 200)
        search = self.admin.get('/api/approvals?search=My%20Home%20Avatar')
        self.assertEqual(search.status_code, 200)
        self.assertGreater(len(search.json), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
