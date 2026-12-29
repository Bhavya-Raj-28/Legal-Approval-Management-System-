# CSCD — Legal Approval Management System (My Home Group)

Layout:

| Folder | Contents |
|--------|----------|
| `client/` | Frontend (`static/`, `templates/`) |
| `server/` | Flask API, domain modules, and `wsgi.py` (Gunicorn entry) |
| `tests/` | Verification suites (`verify_*.py`) |
| `docs/` | Full documentation (`docs/README.md`) and [production deployment](docs/DEPLOYMENT.md) |
| `deploy/` | Linux systemd units, nginx example, Gunicorn helper scripts |

**Start (Windows dev):** `run_app.bat`  
**Tests:** `run_tests.bat`  
**Production (Linux):** see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — Gunicorn + persistent `/var/lib/cscd` data. Do not deploy until that guide is followed on the target host.

The original OneDrive `legal_approvals.db` at the project root is never opened or modified by the app, seed, tests, or production config. Development data lives under `%LOCALAPPDATA%\CSCD\dev-data\` (Windows) or `~/.local/share/cscd/dev-data` (Linux). Production data must use a separate path such as `/var/lib/cscd/`.
