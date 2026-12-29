"""
Gunicorn configuration for CSCD on Linux.

Override bind / workers via environment variables (see .env.example).
Run from the repository root:

    export PYTHONPATH="${PWD}/server"
    set -a; source .env; set +a
    gunicorn -c gunicorn.conf.py wsgi:app
"""
import os

# Listen on localhost by default; put nginx (or another reverse proxy) in front for TLS.
bind = os.environ.get('CSCD_BIND', '127.0.0.1:8000')

# Threaded workers suit SQLite + Flask I/O. Keep the count modest: SQLite prefers fewer writers.
workers = int(os.environ.get('CSCD_WEB_WORKERS', '3') or '3')
threads = int(os.environ.get('CSCD_WEB_THREADS', '2') or '2')
worker_class = os.environ.get('CSCD_WORKER_CLASS', 'gthread')

timeout = int(os.environ.get('CSCD_GUNICORN_TIMEOUT', '120') or '120')
graceful_timeout = int(os.environ.get('CSCD_GUNICORN_GRACEFUL_TIMEOUT', '30') or '30')
keepalive = 5
max_requests = int(os.environ.get('CSCD_GUNICORN_MAX_REQUESTS', '1000') or '1000')
max_requests_jitter = 50

accesslog = os.environ.get('CSCD_ACCESS_LOG', '-')
errorlog = os.environ.get('CSCD_ERROR_LOG', '-')
loglevel = os.environ.get('CSCD_LOG_LEVEL', 'info')
capture_output = True

# Do not preload: the in-process reminder scheduler takes a file lock in wsgi.py, which
# must run after fork so only one worker owns it. Schema init remains idempotent.
preload_app = False

# Resolve wsgi:app from server/ without requiring a package install.
wsgi_app = 'wsgi:app'
pythonpath = os.environ.get('CSCD_PYTHONPATH', 'server')

# Forward these into workers when launched via systemd EnvironmentFile.
raw_env = []
for key in (
    'CSCD_DATABASE_PATH',
    'CSCD_UPLOAD_FOLDER',
    'CSCD_DATA_DIR',
    'CSCD_PUBLIC_URL',
    'CSCD_COOKIE_SECURE',
    'CSCD_TRUST_PROXY',
    'CSCD_DISABLE_SCHEDULER',
    'CSCD_DISABLE_EMAIL',
    'CSCD_NOTIFY_TIME',
    'EMAIL',
    'PASSWORD',
    'SMTP_HOST',
    'SMTP_PORT',
):
    value = os.environ.get(key)
    if value is not None and value != '':
        raw_env.append(f'{key}={value}')
