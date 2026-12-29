# CSCD production deployment (Linux)

Prepare the Legal Approval Management System for a Linux host (including GPU servers used as general compute). **This document does not deploy the application** — it describes how to install and run it when you are ready.

## Goals

- Serve the existing Flask app with **Gunicorn** (not the Flask development server).
- Keep **database and uploads** on a persistent path outside the application tree.
- Load secrets from a **server-only `.env`** file (never commit it).
- **Never open or modify** the project-root `legal_approvals.db` (the original / OneDrive copy).

All product features (login, workflow, documents, notifications, SMTP, reports) stay the same; only the process model and paths change.

## Architecture

```
Browser ──HTTPS──► nginx ──► Gunicorn (127.0.0.1:8000) ──► Flask (wsgi:app)
                                      │
                                      ├── /var/lib/cscd/legal_approvals.db
                                      └── /var/lib/cscd/uploads/
systemd timer ──► python server/run_notifications.py   (daily reminders)
```

## 1. Server prerequisites

On Ubuntu/Debian (adjust for your distribution):

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nginx
# Optional TLS:
# sudo apt install -y certbot python3-certbot-nginx
```

Create a system user and persistent data directory:

```bash
sudo useradd --system --home /var/lib/cscd --shell /usr/sbin/nologin cscd
sudo mkdir -p /var/lib/cscd/uploads
sudo chown -R cscd:cscd /var/lib/cscd
sudo chmod 750 /var/lib/cscd
```

## 2. Install the application

Place the repository where you want it (example `/opt/cscd`). Do **not** run the app against files that still live under OneDrive sync folders.

```bash
sudo mkdir -p /opt/cscd
sudo rsync -a --exclude '.venv' --exclude '__pycache__' ./ /opt/cscd/
sudo chown -R cscd:cscd /opt/cscd

cd /opt/cscd
sudo -u cscd python3 -m venv .venv
sudo -u cscd .venv/bin/pip install --upgrade pip
sudo -u cscd .venv/bin/pip install -r requirements.txt
```

`requirements.txt` includes Flask, python-dotenv, and **gunicorn**.

## 3. Secure environment file

```bash
sudo -u cscd cp /opt/cscd/.env.example /opt/cscd/.env
sudo -u cscd chmod 600 /opt/cscd/.env
sudo -u cscd nano /opt/cscd/.env
```

Required production settings:

| Variable | Purpose |
|----------|---------|
| `CSCD_DATABASE_PATH` | Persistent SQLite file, e.g. `/var/lib/cscd/legal_approvals.db` |
| `CSCD_UPLOAD_FOLDER` | Persistent uploads, e.g. `/var/lib/cscd/uploads` |
| `CSCD_PUBLIC_URL` | Public `https://…` origin for email deep links |
| `CSCD_COOKIE_SECURE=yes` | Secure session cookies (HTTPS) |
| `CSCD_TRUST_PROXY=yes` | Trust `X-Forwarded-*` from nginx |
| `EMAIL` / `PASSWORD` | SMTP (Gmail App Password) |
| `CSCD_DISABLE_SCHEDULER=yes` | Use the systemd timer instead of every worker scheduling |

**Do not set** `CSCD_ALLOW_SEED=yes`, `CSCD_EXPOSE_VERIFICATION_CODE=yes`, or `CSCD_TODAY` in production.  
**Do not** point `CSCD_DATABASE_PATH` at `/opt/cscd/legal_approvals.db` or any OneDrive path — the process refuses those locations.

Validate without starting the app:

```bash
sudo -u cscd bash /opt/cscd/deploy/check_env.sh
```

## 4. First-time database

With paths set, the first Gunicorn start runs `init_db()` (additive schema only) against the **production** file under `/var/lib/cscd`. That creates tables if missing; it never reads or writes the original project-root database.

Create the first Legal Manager account through self-registration in the UI, or by a controlled admin process you already use on a non-production copy. Do **not** run `server/seed.py` on the production database (`CSCD_ALLOW_SEED` is refused outside the development-data directory).

## 5. Run with Gunicorn

Manual smoke start (foreground):

```bash
cd /opt/cscd
sudo -u cscd bash deploy/run_gunicorn.sh
```

Or directly:

```bash
cd /opt/cscd
sudo -u cscd bash -lc 'set -a; source .env; set +a; export PYTHONPATH=/opt/cscd/server; .venv/bin/gunicorn -c gunicorn.conf.py wsgi:app'
```

Default bind: `127.0.0.1:8000` (override with `CSCD_BIND`).

## 6. systemd service

```bash
sudo cp /opt/cscd/deploy/cscd.service /etc/systemd/system/cscd.service
# Edit paths in the unit if the install is not under /opt/cscd
sudo systemctl daemon-reload
sudo systemctl enable --now cscd.service
sudo systemctl status cscd.service
```

Daily reminders (recommended when `CSCD_DISABLE_SCHEDULER=yes`):

```bash
sudo cp /opt/cscd/deploy/cscd-notify.service /etc/systemd/system/
sudo cp /opt/cscd/deploy/cscd-notify.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cscd-notify.timer
systemctl list-timers | grep cscd
```

## 7. nginx + TLS

1. Copy `deploy/nginx.example.conf`, set your hostname and certificate paths.
2. Enable the site and reload nginx.
3. Confirm `CSCD_PUBLIC_URL`, `CSCD_COOKIE_SECURE`, and `CSCD_TRUST_PROXY` match HTTPS.

## 8. GPU server notes

CSCD does not use the GPU. On a shared GPU host:

- Bind Gunicorn to localhost and expose only through nginx (or an internal firewall).
- Keep `/var/lib/cscd` on local disk (or a dedicated volume), not on a synced laptop folder.
- Limit `CSCD_WEB_WORKERS` if the machine is busy with training jobs (start with 2–3).

## 9. Backups

Back up these paths on a schedule (stop writes briefly or use filesystem snapshots):

- `/var/lib/cscd/legal_approvals.db` (and `-wal`/`-shm` if present)
- `/var/lib/cscd/uploads/`

Never restore backups over the original OneDrive `legal_approvals.db` used for archival reference.

## 10. Verification before go-live

On a build/CI machine or the server venv (with **test** temp paths only — never production paths):

```bash
export PYTHONPATH="$PWD/server:$PWD/tests"
# Windows: run_tests.bat
# Linux:
for f in tests/verify_*.py; do python "$f" || exit 1; done
```

Automated suites create their own temporary databases and set `CSCD_DISABLE_EMAIL=yes`; they do not send real mail and do not touch `/var/lib/cscd` or the project-root original database.

## 11. What this release adds

| Path | Role |
|------|------|
| `server/wsgi.py` | Production WSGI entry (`init_db`, ProxyFix, one-shot scheduler lock) |
| `gunicorn.conf.py` | Workers, bind, logging |
| `deploy/run_gunicorn.sh` | Safe start script |
| `deploy/cscd.service` | systemd unit for the web app |
| `deploy/cscd-notify.service` + `.timer` | Daily notification check |
| `deploy/nginx.example.conf` | TLS reverse-proxy example |
| `deploy/check_env.sh` | Pre-flight env validation |
| `.env.example` | Full production variable list |

Local Windows development remains `run_app.bat` → Flask on `127.0.0.1:5000` with `%LOCALAPPDATA%\CSCD\dev-data\`.
