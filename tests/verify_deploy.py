"""
Static checks for production deployment artifacts (Gunicorn, env template, deploy units).

Does not start Gunicorn, open the original database, or send email.
"""
import _bootstrap  # noqa: F401
import os
import unittest

from database import (
    legacy_db_path, production_data_dir, production_db_path, production_upload_folder,
    protected_database_reason,
)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def _read(*parts):
    path = os.path.join(ROOT, *parts)
    with open(path, encoding='utf-8') as handle:
        return handle.read()


class TestProductionArtifacts(unittest.TestCase):
    def test_01_required_deploy_files_exist(self):
        required = [
            ('server', 'wsgi.py'),
            ('gunicorn.conf.py',),
            ('.env.example',),
            ('docs', 'DEPLOYMENT.md'),
            ('deploy', 'run_gunicorn.sh'),
            ('deploy', 'check_env.sh'),
            ('deploy', 'cscd.service'),
            ('deploy', 'cscd-notify.service'),
            ('deploy', 'cscd-notify.timer'),
            ('deploy', 'nginx.example.conf'),
        ]
        for parts in required:
            path = os.path.join(ROOT, *parts)
            self.assertTrue(os.path.isfile(path), f'missing {os.path.join(*parts)}')

    def test_02_requirements_list_gunicorn(self):
        text = _read('requirements.txt')
        self.assertIn('gunicorn', text)

    def test_03_env_example_has_secure_production_keys(self):
        text = _read('.env.example')
        for key in (
            'CSCD_DATABASE_PATH', 'CSCD_UPLOAD_FOLDER', 'CSCD_PUBLIC_URL',
            'CSCD_COOKIE_SECURE', 'CSCD_TRUST_PROXY', 'CSCD_DISABLE_SCHEDULER',
            'CSCD_BIND', 'EMAIL', 'PASSWORD',
        ):
            self.assertIn(key, text)
        self.assertIn('/var/lib/cscd', text)
        self.assertNotIn('CSCD_ALLOW_SEED=yes', text)

    def test_04_wsgi_uses_init_db_and_proxy_fix(self):
        text = _read('server', 'wsgi.py')
        self.assertIn('init_db', text)
        self.assertIn('ProxyFix', text)
        self.assertIn('CSCD_TRUST_PROXY', text)
        self.assertIn('start_scheduler', text)

    def test_05_production_paths_are_not_the_original_database(self):
        previous = os.environ.pop('CSCD_DATA_DIR', None)
        try:
            self.assertEqual(production_data_dir(), '/var/lib/cscd')
            self.assertEqual(production_db_path(), os.path.join('/var/lib/cscd', 'legal_approvals.db'))
            self.assertEqual(production_upload_folder(), os.path.join('/var/lib/cscd', 'uploads'))
            self.assertNotEqual(
                os.path.normcase(os.path.abspath(production_db_path())),
                os.path.normcase(os.path.abspath(legacy_db_path())),
            )
            self.assertIsNone(protected_database_reason(production_db_path()))
        finally:
            if previous is not None:
                os.environ['CSCD_DATA_DIR'] = previous

    def test_06_gunicorn_config_binds_locally_by_default(self):
        text = _read('gunicorn.conf.py')
        self.assertIn('127.0.0.1:8000', text)
        self.assertIn('wsgi:app', text)
        self.assertIn('preload_app = False', text)

    def test_07_deployment_doc_forbids_original_db_and_real_deploy_here(self):
        text = _read('docs', 'DEPLOYMENT.md')
        self.assertIn('legal_approvals.db', text)
        self.assertIn('Gunicorn', text)
        self.assertIn('/var/lib/cscd', text)
        self.assertIn('does not deploy', text.lower())


if __name__ == '__main__':
    unittest.main(verbosity=2)
