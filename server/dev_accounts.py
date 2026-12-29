"""
Create the development-only login accounts in the explicitly configured development database.

    python dev_accounts.py                    # create missing accounts; existing passwords are kept
    python dev_accounts.py --reset-passwords  # issue new passwords for all four accounts

Safety (the same guards as seed.py):
- CSCD_ALLOW_SEED=yes must be set, and CSCD_DATABASE_PATH must point inside the dedicated
  development-data directory. The original legal_approvals.db and anything under OneDrive are refused.
- Before the one-time schema upgrade of an existing database, a consistent backup copy is written
  to <dev-data>\\backups.
- Passwords are random, stored only as Werkzeug hashes, and written once to
  <dev-data>\\DEV_CREDENTIALS.txt (outside the project and OneDrive) and to this terminal.

These are local test accounts only. No company email, SSO or other external identity is used.
Prefer setup_dev_accounts.bat, which sets the environment for you.
"""
import os
import secrets
import sqlite3
import sys
from datetime import datetime

from auth import hash_password, password_problem
from database import assert_seed_allowed, development_data_dir, init_db

# (username, role, email of the sample employee this account is attached to, fallback display name)
# Attaching to the sample employees keeps their existing assignments, "My Assigned" queue and
# audit history meaningful. If a sample employee is missing, a new user row is created with a
# reserved ".invalid" placeholder address.
# Username `admin` is retained for continuity with existing local credentials; the role is Legal Manager.
DEV_ACCOUNTS = [
    ('admin',         'Legal Manager',   'vikram.sharma@myhomegroup.example',    'Development Legal Manager'),
    ('legal_manager', 'Legal Manager',   'pooja.nambiar@myhomegroup.example',    'Development Legal Manager 2'),
    ('legal_exec',    'Legal Executive', 'kiran.reddy@myhomegroup.example',      'Development Legal Executive'),
]

# No look-alike characters (0/O, 1/l/I) so passwords are easy to type from the terminal.
_PASSWORD_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'


def generate_password(length=16):
    return ''.join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(length))


def _initials(name):
    return ''.join(part[0].upper() for part in name.split()[:2])


def ensure_dev_accounts(db_path, passwords=None, reset=False):
    """Create (or, with reset=True, re-password) the development accounts in db_path.

    Returns {username: (status, password_or_None)} where status is 'created', 'reset' or
    'exists'. The password is returned only when one was set by this call. Refuses protected
    databases (through init_db) before touching anything.
    """
    passwords = passwords or {}
    init_db(db_path)   # additive auth migration; raises for the original / OneDrive database
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    result = {}
    try:
        for username, role, email, fallback_name in DEV_ACCOUNTS:
            row = conn.execute("SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username,)).fetchone()
            if row is not None and row['password_hash'] and not reset:
                result[username] = ('exists', None)
                continue

            password = passwords.get(username) or generate_password()
            problem = password_problem(password)
            if problem:
                raise ValueError(f'{username}: {problem}')
            digest = hash_password(password)

            if row is None:
                # Attach to the sample employee when it exists and has no login yet.
                row = conn.execute(
                    "SELECT * FROM users WHERE email = ? AND username IS NULL", (email,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO users (name, email, role, department, avatar, username, password_hash) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (fallback_name, f'{username}@cscd.invalid', role,
                     'Legal & Regulatory Compliance', _initials(fallback_name), username, digest))
                status = 'created'
            else:
                if row['role'] != role:
                    raise ValueError(f"{username}: user id {row['id']} has role {row['role']!r}, expected {role!r}.")
                had_password = bool(row['password_hash'])
                conn.execute(
                    "UPDATE users SET username = ?, password_hash = ?, active = 1, "
                    "failed_login_attempts = 0, locked_until = NULL WHERE id = ?",
                    (username, digest, row['id']))
                status = 'reset' if had_password else 'created'
            conn.execute("DELETE FROM auth_sessions WHERE user_id = "
                         "(SELECT id FROM users WHERE username = ? COLLATE NOCASE)", (username,))
            result[username] = (status, password)
        # Access is location-scoped and fail-closed: give accounts without a city a default one.
        from locations import grant_cities
        for username, role, _email, _name in DEV_ACCOUNTS:
            row = conn.execute("SELECT id FROM users WHERE username = ? COLLATE NOCASE", (username,)).fetchone()
            if row and not conn.execute("SELECT 1 FROM user_locations WHERE user_id = ?", (row['id'],)).fetchone():
                grant_cities(conn, row['id'],
                             ('HYDERABAD', 'BANGALORE') if role == 'Legal Manager' else ('HYDERABAD',))
        conn.commit()
    finally:
        conn.close()
    return result


def _needs_upgrade(db_path):
    """True when db_path exists but has not had the authentication migration yet."""
    if not os.path.exists(db_path):
        return False
    conn = sqlite3.connect(db_path)
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
        return bool(columns) and 'password_hash' not in columns
    finally:
        conn.close()


def _backup(db_path):
    folder = os.path.join(os.path.dirname(db_path), 'backups')
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, f"legal_approvals-before-auth-{datetime.now():%Y%m%d-%H%M%S}.db")
    source = sqlite3.connect(db_path)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return target


def _read_credentials_file(path):
    known = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as handle:
            for line in handle:
                name, sep, value = line.partition(' : ')
                if sep and name.strip() in {account[0] for account in DEV_ACCOUNTS}:
                    known[name.strip()] = value.strip()
    return known


def main(argv):
    reset = '--reset-passwords' in argv
    target = assert_seed_allowed()     # CSCD_ALLOW_SEED=yes, inside dev-data, never the original DB
    print(f'Development database: {target}')

    if _needs_upgrade(target):
        print(f'Backup before one-time upgrade: {_backup(target)}')

    outcome = ensure_dev_accounts(target, reset=reset)

    credentials_path = os.path.join(development_data_dir(), 'DEV_CREDENTIALS.txt')
    known = _read_credentials_file(credentials_path)
    for username, (status, password) in outcome.items():
        if password:
            known[username] = password

    print()
    print('DEVELOPMENT-ONLY TEST ACCOUNTS (local testing; not company credentials)')
    print('-' * 72)
    for username, role, _email, _name in DEV_ACCOUNTS:
        status, password = outcome[username]
        shown = password or known.get(username) or '(unchanged - see DEV_CREDENTIALS.txt or use --reset-passwords)'
        print(f'  {username:<14} {role:<16} {shown}   [{status}]')
    print('-' * 72)

    if any(password for _status, password in outcome.values()):
        with open(credentials_path, 'w', encoding='utf-8') as handle:
            handle.write('DEVELOPMENT-ONLY TEST ACCOUNTS - local testing only. Do not reuse these passwords anywhere.\n')
            handle.write('Format: username : password\n\n')
            for username, role, _email, _name in DEV_ACCOUNTS:
                if username in known:
                    handle.write(f'{username} : {known[username]}\n')
        print(f'Credentials file: {credentials_path}')
    print('Sign in at http://127.0.0.1:5000 after starting the app with run_app.bat.')


if __name__ == '__main__':
    main(sys.argv[1:])
