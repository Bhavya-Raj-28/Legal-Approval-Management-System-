"""
WSGI entry point for production (Gunicorn on Linux).

From the repository root, with a configured `.env`:

    export PYTHONPATH="${PWD}/server"
    gunicorn -c gunicorn.conf.py wsgi:app

Never opens the project-root `legal_approvals.db`. Set CSCD_DATABASE_PATH and
CSCD_UPLOAD_FOLDER to a persistent directory outside the application tree
(for example /var/lib/cscd).
"""
from __future__ import annotations

import atexit
import logging
import os

from app import app
from database import get_db_path, init_db, production_data_dir
from notifications import start_scheduler

log = logging.getLogger('cscd.wsgi')

_scheduler = None
_scheduler_lock_fd = None


def _enable_proxy_fix():
    if os.environ.get('CSCD_TRUST_PROXY', '').strip().lower() not in ('1', 'true', 'yes'):
        return
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    log.info('ProxyFix enabled (CSCD_TRUST_PROXY).')


def _start_scheduler_once():
    """Start the daily reminder thread at most once per host (safe with multiple workers).

    Prefer CSCD_DISABLE_SCHEDULER=yes in production and a systemd timer for
    `server/run_notifications.py` when running more than one Gunicorn worker.
    """
    global _scheduler, _scheduler_lock_fd
    if os.environ.get('CSCD_DISABLE_SCHEDULER', '').strip().lower() in ('yes', 'true', '1'):
        log.info('In-process scheduler disabled (CSCD_DISABLE_SCHEDULER).')
        return

    lock_dir = os.environ.get('CSCD_DATA_DIR', '').strip() or os.path.dirname(get_db_path())
    os.makedirs(lock_dir, exist_ok=True)
    lock_path = os.path.join(lock_dir, '.cscd_scheduler.lock')
    try:
        import fcntl
    except ImportError:
        # Windows / non-Unix: only safe with a single process (python server/app.py).
        _scheduler = start_scheduler()
        return

    fd = open(lock_path, 'a+', encoding='utf-8')
    try:
        fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fd.close()
        log.info('Scheduler already held by another worker; skipping in this process.')
        return
    fd.seek(0)
    fd.truncate()
    fd.write(str(os.getpid()))
    fd.flush()
    _scheduler_lock_fd = fd
    _scheduler = start_scheduler()

    def _release():
        global _scheduler_lock_fd
        if _scheduler_lock_fd is None:
            return
        try:
            fcntl.flock(_scheduler_lock_fd.fileno(), fcntl.LOCK_UN)
            _scheduler_lock_fd.close()
        except Exception:
            pass
        _scheduler_lock_fd = None

    atexit.register(_release)


_enable_proxy_fix()
# Idempotent schema ensure. Refuses the original OneDrive / project-root database.
init_db()
log.info('WSGI ready. Recommended data root: %s', production_data_dir())
_start_scheduler_once()

# Alias expected by some hosts
application = app
