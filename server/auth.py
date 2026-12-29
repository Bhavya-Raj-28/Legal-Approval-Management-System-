"""
Local authentication, server-side sessions and role-based access control.

Scope: local development/testing. Accounts are local username + password accounts held in the
configured database. There is no company email, SSO or other external identity provider here;
that is meant to replace the login step later (see `authenticate_local` and `/api/auth/login`).

Design
- Passwords are stored only as Werkzeug password hashes (never in plain text, never returned).
- Sessions live on the server (table `auth_sessions`). The browser only holds a random opaque
  token in an HttpOnly, SameSite cookie; the database holds a SHA-256 hash of that token.
  Logout, deactivation and expiry therefore take effect immediately on the server.
- Sessions expire after an idle timeout and after an absolute lifetime.
- State-changing requests need a per-session CSRF token (X-CSRF-Token) and, when the browser
  sends an Origin header, it must match this host.
- Every /api/ route is authenticated by default and must have an entry in ACCESS_RULES.
  A route without a rule is refused (fail closed), so a new endpoint cannot be exposed by accident.
- The acting user always comes from the session. Names and roles sent by the client are ignored.
"""
import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from flask import Blueprint, current_app, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

import audit
from database import get_db_connection
from notifications import app_today, create_notifications

log = logging.getLogger('cscd.auth')

# Retired roles (kept only so migration / historical audit text can still name them):
ADMIN = 'Admin'            # migrated to Legal Manager
MANAGEMENT = 'Management'  # migrated to Legal Executive
MANAGER = 'Legal Manager'
EXECUTIVE = 'Legal Executive'
ROLES = (MANAGER, EXECUTIVE)


def _int_env(name, default):
    try:
        return max(1, int(os.environ.get(name, '').strip() or default))
    except ValueError:
        return default


SESSION_COOKIE = 'cscd_session'
IDLE_TIMEOUT = timedelta(minutes=_int_env('CSCD_IDLE_TIMEOUT_MINUTES', 30))
ABSOLUTE_TIMEOUT = timedelta(hours=_int_env('CSCD_SESSION_MAX_HOURS', 12))
MAX_FAILED_LOGINS = _int_env('CSCD_MAX_FAILED_LOGINS', 5)
LOCKOUT = timedelta(minutes=_int_env('CSCD_LOCKOUT_MINUTES', 15))
# Set CSCD_COOKIE_SECURE=1 when the application is served over HTTPS.
COOKIE_SECURE = os.environ.get('CSCD_COOKIE_SECURE', '').strip().lower() in ('1', 'true', 'yes')
# Refresh last_seen at most this often, so ordinary requests do not each write to the database.
_TOUCH_INTERVAL = timedelta(seconds=60)

MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128
MAX_USERNAME_LENGTH = 64

UNSAFE_METHODS = ('POST', 'PUT', 'PATCH', 'DELETE')
_TIME_FORMAT = '%Y-%m-%d %H:%M:%S'

# A real hash to compare against when the username does not exist, so a wrong username and a
# wrong password take about the same time.
_DUMMY_HASH = generate_password_hash(secrets.token_hex(16))

auth_bp = Blueprint('auth', __name__)


# ---------------------------------------------------------------------------
# Access rules: who may call which endpoint. Object-level rules (e.g. a Legal Executive may
# only change approvals assigned to them) are enforced inside the routes.
# ---------------------------------------------------------------------------
ALL = frozenset(ROLES)
PRIVILEGED = frozenset({MANAGER})                              # Legal Manager (org administration)
CASE_WORKERS = frozenset({MANAGER, EXECUTIVE})                 # roles that may create/update work
REPORT_VIEWERS = frozenset({MANAGER})                          # Legal Manager only

ACCESS_RULES = {
    # Dashboard
    ('get_dashboard_stats', 'GET'): ALL,
    # Projects
    ('manage_projects', 'GET'): ALL,
    ('manage_projects', 'POST'): PRIVILEGED,
    ('project_details', 'GET'): ALL,
    ('project_details', 'PUT'): PRIVILEGED,
    ('project_details', 'DELETE'): PRIVILEGED,
    ('project_cover', 'GET'): ALL,
    ('project_cover', 'POST'): PRIVILEGED,
    ('project_cover', 'DELETE'): PRIVILEGED,
    # Approvals and workflow
    ('manage_approvals', 'GET'): ALL,
    ('manage_approvals', 'POST'): CASE_WORKERS,
    ('approval_detail', 'GET'): ALL,
    ('approval_detail', 'PUT'): CASE_WORKERS,            # executives: assigned approvals only
    ('approval_detail', 'DELETE'): PRIVILEGED,
    ('update_approval_status', 'PATCH'): CASE_WORKERS,   # executives: assigned approvals only
    ('assign_approval', 'PATCH'): PRIVILEGED,
    ('internal_review', 'POST'): PRIVILEGED,
    ('lifecycle.approval_workflow', 'GET'): ALL,           # which moves the status form offers
    ('lifecycle.set_priority', 'PATCH'): CASE_WORKERS,     # executives: assigned approvals only
    # Expedite requests: executives ask (assigned approvals only); Legal Manager decides.
    ('lifecycle.approval_expedite', 'GET'): ALL,
    ('lifecycle.approval_expedite', 'POST'): CASE_WORKERS,
    ('lifecycle.list_expedite_requests', 'GET'): ALL,
    ('lifecycle.decide_expedite_request', 'PATCH'): CASE_WORKERS,   # approve / reject: managers only (in the route)
    # Renewals
    ('lifecycle.approval_renewals', 'GET'): ALL,
    ('lifecycle.approval_renewals', 'POST'): CASE_WORKERS,          # executives: assigned approvals only
    ('lifecycle.list_renewals', 'GET'): ALL,
    ('lifecycle.update_renewal_status', 'PATCH'): CASE_WORKERS,     # executives: assigned approvals only
    # Required-document checklist (executives: assigned approvals only, checked in the route)
    ('checklist.approval_checklist', 'GET'): ALL,
    ('checklist.approval_checklist', 'POST'): CASE_WORKERS,
    ('checklist.checklist_item', 'PATCH'): CASE_WORKERS,
    ('checklist.checklist_item', 'DELETE'): CASE_WORKERS,
    # Documents
    ('manage_documents', 'GET'): ALL,
    ('manage_documents', 'POST'): CASE_WORKERS,          # executives: assigned approvals only
    ('download_document', 'GET'): ALL,
    ('preview_document', 'GET'): ALL,
    ('preview_document_content', 'GET'): ALL,
    ('verify_document', 'PATCH'): PRIVILEGED,
    ('delete_document', 'DELETE'): CASE_WORKERS,         # executives: own / assigned documents only
    # Deadlines and renewals
    ('get_deadlines', 'GET'): ALL,
    ('add_verified_deadline', 'POST'): PRIVILEGED,       # Legal Manager only
    # Reports
    ('get_reports_summary', 'GET'): REPORT_VIEWERS,
    ('export_csv_report', 'GET'): REPORT_VIEWERS,
    # Users, reference data, notifications (notifications are filtered per user)
    ('manage_users', 'GET'): ALL,
    ('manage_users', 'POST'): PRIVILEGED,
    ('get_authorities', 'GET'): ALL,
    ('get_approval_catalog', 'GET'): ALL,
    ('list_locations', 'GET'): ALL,
    ('user_locations', 'GET'): ALL,
    ('user_locations', 'PUT'): PRIVILEGED,
    ('get_notifications', 'GET'): ALL,
    ('mark_notification_read', 'PATCH'): ALL,
    ('mark_all_notifications_read', 'POST'): ALL,
    ('run_notification_check_now', 'POST'): PRIVILEGED,  # idempotent; returns counts only
    # Notification inbox: every action is on the signed-in user's own view only
    ('mark_notification_unread', 'PATCH'): ALL,
    ('dismiss_notification', 'DELETE'): ALL,
    ('clear_read_notifications', 'POST'): ALL,
    ('notification_preferences', 'GET'): ALL,
    ('notification_preferences', 'PUT'): ALL,
    # Own account
    ('auth.change_password', 'POST'): ALL,
    ('auth.complete_onboarding', 'POST'): ALL,
    # User and role management (Legal Manager; reading roles is open to everyone signed in)
    ('accounts.update_user', 'PATCH'): PRIVILEGED,
    ('accounts.deactivate_user', 'POST'): PRIVILEGED,
    ('accounts.activate_user', 'POST'): PRIVILEGED,
    ('accounts.reset_user_password', 'POST'): PRIVILEGED,
    ('accounts.unlock_user', 'POST'): PRIVILEGED,
    ('accounts.list_roles', 'GET'): ALL,
    # Audit history (Legal Manager sees the full history, including sign-in and user events)
    ('audit.list_audit', 'GET'): PRIVILEGED,
    ('audit.export_audit', 'GET'): PRIVILEGED,
    # Chatbot read-only data + grounded ask (object scope enforced in server/chatbot.py / chatbot_rag.py)
    ('chatbot.list_chatbot_approvals', 'GET'): ALL,
    ('chatbot.chatbot_approval_detail', 'GET'): ALL,
    ('chatbot.chatbot_context', 'GET'): ALL,
    ('chatbot.chatbot_ask', 'POST'): ALL,
}


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------
def hash_password(password):
    """Werkzeug password hash (salted, slow). The plain password is never stored."""
    return generate_password_hash(password)


# No look-alike characters (0/O, 1/l/I), so a temporary password is easy to read out and type.
_TEMP_PASSWORD_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'


def generate_temporary_password(length=14):
    """A random one-time password for a new or reset account. The user must change it at first sign-in."""
    return ''.join(secrets.choice(_TEMP_PASSWORD_ALPHABET) for _ in range(length))


def revoke_sessions(conn, user_id, keep_token_hash=None):
    """Sign a user out everywhere (optionally keeping the session making this request)."""
    if keep_token_hash:
        conn.execute("DELETE FROM auth_sessions WHERE user_id = ? AND token_hash != ?", (user_id, keep_token_hash))
    else:
        conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (user_id,))


def password_problem(password):
    """Return a message when a new password is unacceptable, otherwise None."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        return f'Password must be at least {MIN_PASSWORD_LENGTH} characters long.'
    if len(password) > MAX_PASSWORD_LENGTH:
        return f'Password must be at most {MAX_PASSWORD_LENGTH} characters long.'
    return None


# ---------------------------------------------------------------------------
# Time helpers (all stored as UTC text)
# ---------------------------------------------------------------------------
def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _fmt(moment):
    return moment.strftime(_TIME_FORMAT)


def _parse(text):
    try:
        return datetime.strptime(text, _TIME_FORMAT).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
def _token_hash(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def _create_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    now = _now()
    # Purge sessions that are past their absolute lifetime or have been idle too long.
    conn.execute("DELETE FROM auth_sessions WHERE expires_at < ? OR last_seen_at < ?",
                 (_fmt(now), _fmt(now - IDLE_TIMEOUT)))
    conn.execute(
        """INSERT INTO auth_sessions (token_hash, user_id, csrf_token, created_at, last_seen_at, expires_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (_token_hash(token), user_id, csrf, _fmt(now), _fmt(now), _fmt(now + ABSOLUTE_TIMEOUT)),
    )
    return token, csrf


def _attach_session(token):
    """Validate a session token and set g.user / g.csrf_token. Expired sessions are deleted."""
    conn = get_db_connection()
    try:
        row = conn.execute(
            """SELECT s.id AS session_id, s.csrf_token, s.last_seen_at, s.expires_at,
                      u.id, u.name, u.username, u.role, u.avatar, u.department, u.email, u.phone,
                      u.must_change_password, u.email_verified, u.onboarding_completed
               FROM auth_sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND u.active = 1""",
            (_token_hash(token),),
        ).fetchone()
        if row is None:
            return False
        now = _now()
        last_seen = _parse(row['last_seen_at'])
        expires = _parse(row['expires_at'])
        if last_seen is None or expires is None or now >= expires or now - last_seen > IDLE_TIMEOUT:
            conn.execute("DELETE FROM auth_sessions WHERE id = ?", (row['session_id'],))
            conn.commit()
            return False
        if now - last_seen >= _TOUCH_INTERVAL:
            conn.execute("UPDATE auth_sessions SET last_seen_at = ? WHERE id = ?", (_fmt(now), row['session_id']))
            conn.commit()
        g.user = {
            'id': row['id'], 'name': row['name'], 'username': row['username'], 'role': row['role'],
            'avatar': row['avatar'], 'department': row['department'], 'email': row['email'],
            'phone': row['phone'] or '',
            'must_change_password': bool(row['must_change_password']),
            'email_verified': bool(row['email_verified'] if row['email_verified'] is not None else 1),
            'onboarding_completed': bool(row['onboarding_completed'] if row['onboarding_completed'] is not None else 1),
        }
        g.session_token_hash = _token_hash(token)
        g.csrf_token = row['csrf_token']
        return True
    finally:
        conn.close()


def serialize_user(user):
    badge = {
        MANAGER: 'Legal Manager',
        EXECUTIVE: 'Legal Executive',
    }.get(user['role'], user['role'])
    # sqlite3.Row supports key access; missing keys (older sessions) fall back safely.
    def _flag(key, default=0):
        try:
            return bool(user[key])
        except (IndexError, KeyError):
            return bool(default)

    def _field(key, default=None):
        try:
            return user[key]
        except (IndexError, KeyError):
            return default

    body = {
        'id': user['id'],
        'name': user['name'],
        'username': user['username'],
        'email': _field('email'),
        'phone': _field('phone') or '',
        'role': user['role'],
        'avatar': user['avatar'],
        'department': user['department'],
        'badge': badge,
        'must_change_password': _flag('must_change_password'),
        'email_verified': _flag('email_verified', 1),
        'onboarding_completed': _flag('onboarding_completed', 1),
    }
    return body


def serialize_user_with_locations(user, conn):
    """Session user payload including location / city-toggle flags."""
    body = serialize_user(user)
    from locations import attach_user_locations, ensure_location_schema
    ensure_location_schema(conn)
    attach_user_locations(conn, body)
    return body


def _set_session_cookie(response, token):
    # No max_age: a browser session cookie. The server enforces idle and absolute expiry.
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite='Lax', secure=COOKIE_SECURE, path='/')


def _clear_session_cookie(response):
    response.set_cookie(SESSION_COOKIE, '', expires=0, max_age=0, httponly=True, samesite='Lax',
                        secure=COOKIE_SECURE, path='/')


# ---------------------------------------------------------------------------
# Request gate
# ---------------------------------------------------------------------------
def error_response(message, status, code=None, **extra):
    body = {'error': message}
    if code:
        body['code'] = code
    body.update(extra)
    return jsonify(body), status


def forbidden(message='You do not have permission to perform this action.'):
    return error_response(message, 403, 'forbidden')


def _origin_ok():
    origin = request.headers.get('Origin')
    if not origin:
        return True
    return urlparse(origin).netloc.lower() == (request.host or '').lower()


def _enforce_access():
    if not request.path.startswith('/api/'):
        return None
    g.user = None
    g.csrf_token = None
    g.stale_session = False
    token = request.cookies.get(SESSION_COOKIE)
    if token and not _attach_session(token):
        g.stale_session = True

    method = request.method
    if method in UNSAFE_METHODS and not _origin_ok():
        return error_response('Cross-origin request rejected.', 403, 'bad_origin')

    endpoint = request.endpoint
    _PUBLIC_AUTH = (
        'auth.login', 'auth.me', 'auth.logout',
        'auth.register', 'auth.verify_email', 'auth.resend_verification',
    )
    if endpoint in _PUBLIC_AUTH or method == 'OPTIONS':
        return None

    if g.user is None:
        message = 'Your session has expired. Please sign in again.' if g.stale_session else 'Authentication required.'
        return error_response(message, 401, 'auth_required')

    if method in UNSAFE_METHODS:
        supplied = request.headers.get('X-CSRF-Token', '')
        if not supplied or not hmac.compare_digest(supplied, g.csrf_token):
            return error_response('Missing or invalid CSRF token. Reload the page and try again.', 403, 'csrf')

    if endpoint is None:          # unknown URL: let Flask answer 404
        return None
    # A password set or reset by an administrator is temporary: until it is changed the only
    # things the account may do are change it and sign out.
    if g.user.get('must_change_password') and endpoint != 'auth.change_password':
        return error_response('You must change your temporary password before continuing.', 403,
                              'password_change_required')
    # Self-registered accounts finish onboarding before using the rest of the application.
    if (not g.user.get('onboarding_completed')
            and endpoint not in ('auth.complete_onboarding', 'auth.change_password')):
        return error_response('Please finish onboarding before continuing.', 403, 'onboarding_required')
    allowed = ACCESS_RULES.get((endpoint, 'GET' if method == 'HEAD' else method))
    if allowed is None:
        current_app.logger.error('No access rule for %s %s; refusing the request.', method, endpoint)
        return forbidden('This action is not available.')
    if g.user['role'] not in allowed:
        return forbidden(f"The {g.user['role']} role is not permitted to perform this action.")
    return None


def _finalize_response(response):
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'same-origin')
    if request.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
        if g.get('stale_session'):
            _clear_session_cookie(response)
    return response


def init_auth(app):
    """Register the access gate, response headers and /api/auth/* routes on the app."""
    app.register_blueprint(auth_bp)
    app.before_request(_enforce_access)
    app.after_request(_finalize_response)


# ---------------------------------------------------------------------------
# Object-level helpers used by routes
# ---------------------------------------------------------------------------
def is_privileged():
    return g.user['role'] in PRIVILEGED


def deny_unless_assignee(approval):
    """None when the current user may modify this approval, otherwise a 403 response.
    Admins and Legal Managers may modify any approval; a Legal Executive only one they are
    assigned to (including multi-assignee approvals)."""
    if is_privileged():
        return None
    if g.user['role'] == EXECUTIVE:
        try:
            assigned = approval['assigned_to_id']
            if assigned is not None and int(assigned) == int(g.user['id']):
                return None
        except (TypeError, ValueError, KeyError):
            pass
        keys = approval.keys() if hasattr(approval, 'keys') else approval
        approval_id = approval['id'] if 'id' in keys else None
        if approval_id is not None:
            from assignees import user_is_assignee
            conn = get_db_connection()
            try:
                if user_is_assignee(conn, approval_id, g.user['id']):
                    return None
            finally:
                conn.close()
    return forbidden('You can only modify approvals that are assigned to you.')


# ---------------------------------------------------------------------------
# /api/auth/*
# ---------------------------------------------------------------------------
def _notify_admins_of_lock(conn, user, locked_until):
    """Tell active Legal Managers that an account was locked (once per lock)."""
    managers = [r['id'] for r in conn.execute(
        "SELECT id FROM users WHERE role = 'Legal Manager' AND active = 1")]
    create_notifications(
        conn, None, None, f"ACCOUNT LOCKED: {user['name']}",
        f"{user['name']} ({user['username']}) was locked out after repeated failed sign-ins until {locked_until} UTC. "
        "You can unlock the account under Users & Settings.",
        'WARNING', [a for a in managers if a != user['id']], reminder_type='ACCOUNT', milestone='LOCKED',
        target_date=locked_until[:10], dedupe_key=f"LOCK:{user['id']}:{locked_until}")


def authenticate_local(conn, username, password):
    """Check a username (or Gmail address) and password against the local users table.

    Returns (user_row, None) on success or (None, error_response) on failure. This is the one
    place that would be replaced when the company authentication system is connected.
    """
    user = conn.execute("SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username,)).fetchone()
    if user is None and '@' in username:
        user = conn.execute("SELECT * FROM users WHERE lower(email) = lower(?)", (username,)).fetchone()
    now = _now()

    if user is not None:
        locked_until = _parse(user['locked_until'])
        if locked_until and now < locked_until:
            minutes = max(1, int((locked_until - now).total_seconds() // 60) + 1)
            return None, error_response(
                f"Too many failed sign-in attempts. Try again in {minutes} {'minute' if minutes == 1 else 'minutes'}.", 429, 'locked',
                retry_after_seconds=int((locked_until - now).total_seconds()))

    stored_hash = user['password_hash'] if user is not None and user['password_hash'] else _DUMMY_HASH
    password_ok = check_password_hash(stored_hash, password)
    can_login = user is not None and bool(user['password_hash']) and user['active'] == 1

    if not (password_ok and can_login):
        if user is not None and user['password_hash']:
            attempts = (user['failed_login_attempts'] or 0) + 1
            who = {'id': user['id'], 'name': user['name'], 'role': user['role']}
            reason = 'wrong password' if user['active'] == 1 else 'the account is deactivated'
            if attempts >= MAX_FAILED_LOGINS:
                locked_until = _fmt(now + LOCKOUT)
                conn.execute("UPDATE users SET failed_login_attempts = 0, locked_until = ? WHERE id = ?",
                             (locked_until, user['id']))
                current_app.logger.warning('Account id=%s locked after repeated failed sign-ins.', user['id'])
                audit.record(conn, 'LOGIN_LOCKED',
                             f"{user['name']}'s account was locked for {int(LOCKOUT.total_seconds() // 60)} minutes "
                             f"after {MAX_FAILED_LOGINS} failed sign-ins.", 'AUTH', actor=who,
                             entity_type='user', entity_id=user['id'], entity_label=user['username'])
                _notify_admins_of_lock(conn, user, locked_until)
            else:
                conn.execute("UPDATE users SET failed_login_attempts = ? WHERE id = ?", (attempts, user['id']))
                audit.record(conn, 'LOGIN_FAILED', f"Failed sign-in for {user['name']} ({reason}); "
                             f"attempt {attempts} of {MAX_FAILED_LOGINS}.", 'AUTH', actor=who,
                             entity_type='user', entity_id=user['id'], entity_label=user['username'])
            conn.commit()
        # One message for unknown user, wrong password and disabled account.
        return None, error_response('Invalid username or password.', 401, 'invalid_credentials')

    # Self-registered accounts must verify Gmail before the first sign-in.
    try:
        verified = int(user['email_verified'] if user['email_verified'] is not None else 1)
    except (KeyError, IndexError, TypeError, ValueError):
        verified = 1
    if verified != 1:
        return None, error_response(
            'Verify your Gmail address before signing in. Check your inbox for the 6-digit code.',
            403, 'email_unverified', email=user['email'])

    conn.execute("UPDATE users SET failed_login_attempts = 0, locked_until = NULL, last_login_at = ? WHERE id = ?",
                 (_fmt(now), user['id']))
    return user, None


@auth_bp.route('/api/auth/login', methods=['POST'])
def login():
    data = request.get_json(silent=True) or {}
    username = data.get('username')
    password = data.get('password')
    if (not isinstance(username, str) or not isinstance(password, str)
            or not username.strip() or not password):
        return error_response('Enter your username (or Gmail) and password.', 400, 'missing_credentials')
    username = username.strip()
    # Email logins can be longer than MAX_USERNAME_LENGTH; cap at a sane mailbox length.
    if len(username) > 254 or len(password) > MAX_PASSWORD_LENGTH:
        return error_response('Invalid username or password.', 401, 'invalid_credentials')

    # Optional sign-in tunnel: manager portal accepts only Legal Manager; user portal only Legal Executive.
    # Omitted / unknown portal keeps the previous behaviour (any active role) for scripts and tests.
    portal_raw = data.get('portal')
    portal = portal_raw.strip().lower() if isinstance(portal_raw, str) else ''
    if portal in ('admin',):
        portal = 'manager'
    if portal in ('executive',):
        portal = 'user'
    if portal and portal not in ('manager', 'user'):
        return error_response('Choose Manager sign-in or User sign-in.', 400, 'invalid_portal')

    # Retry briefly if the reminder/email worker holds SQLite (startup mail batches).
    last_error = None
    for attempt in range(4):
        conn = get_db_connection()
        try:
            user, failure = authenticate_local(conn, username, password)
            if failure is not None:
                return failure
            if portal == 'manager' and user['role'] != MANAGER:
                return error_response(
                    'This account uses User sign-in, not the Manager portal.',
                    403, 'wrong_portal', portal='user')
            if portal == 'user' and user['role'] != EXECUTIVE:
                return error_response(
                    'This account uses Manager sign-in, not the User portal.',
                    403, 'wrong_portal', portal='manager')
            token, csrf = _create_session(conn, user['id'])
            audit.record(conn, 'LOGIN_SUCCESS',
                         f"{user['name']} signed in"
                         + (f" via {portal} portal." if portal else "."),
                         'AUTH',
                         actor={'id': user['id'], 'name': user['name'], 'role': user['role']},
                         entity_type='user', entity_id=user['id'], entity_label=user['username'])
            user_payload = serialize_user_with_locations(user, conn)
            conn.commit()
            last_error = None
            break
        except sqlite3.OperationalError as exc:
            last_error = exc
            log.warning('Sign-in database busy (attempt %s/4): %s', attempt + 1, exc)
            time.sleep(0.35 * (attempt + 1))
        finally:
            conn.close()
    if last_error is not None:
        return error_response(
            'The server is busy finishing background mail. Please try signing in again in a moment.',
            503, 'database_busy')

    response = jsonify({
        'success': True,
        'user': user_payload,
        'csrf_token': csrf,
        'idle_timeout_seconds': int(IDLE_TIMEOUT.total_seconds()),
        'today': app_today().isoformat(),
    })
    _set_session_cookie(response, token)
    g.stale_session = False       # the new cookie replaces any stale one; do not clear it afterwards
    return response


@auth_bp.route('/api/auth/register', methods=['POST'])
def register():
    from registration import register_account
    return register_account()


@auth_bp.route('/api/auth/verify-email', methods=['POST'])
def verify_email():
    from registration import verify_email as _verify
    return _verify()


@auth_bp.route('/api/auth/resend-verification', methods=['POST'])
def resend_verification():
    from registration import resend_verification as _resend
    return _resend()


@auth_bp.route('/api/auth/complete-onboarding', methods=['POST'])
def complete_onboarding():
    from registration import complete_onboarding as _complete
    return _complete()


@auth_bp.route('/api/auth/me', methods=['GET'])
def me():
    if g.user is None:
        return jsonify({'authenticated': False})
    conn = get_db_connection()
    try:
        user_payload = serialize_user_with_locations(g.user, conn)
    finally:
        conn.close()
    return jsonify({
        'authenticated': True,
        'user': user_payload,
        'csrf_token': g.csrf_token,
        'idle_timeout_seconds': int(IDLE_TIMEOUT.total_seconds()),
        'today': app_today().isoformat(),
    })


@auth_bp.route('/api/auth/logout', methods=['POST'])
def logout():
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        conn = get_db_connection()
        try:
            deleted = conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_token_hash(token),)).rowcount
            if deleted and g.get('user'):
                audit.record(conn, 'LOGOUT', f"{g.user['name']} signed out.", 'AUTH',
                             entity_type='user', entity_id=g.user['id'], entity_label=g.user['username'])
            conn.commit()
        finally:
            conn.close()
    response = jsonify({'success': True})
    _clear_session_cookie(response)
    return response


@auth_bp.route('/api/auth/change-password', methods=['POST'])
def change_password():
    """The signed-in user changes their own password. The current password is required, a wrong
    one counts towards the same lockout as a wrong sign-in, and every other session of the
    account is ended."""
    data = request.get_json(silent=True) or {}
    current = data.get('current_password')
    new = data.get('new_password')
    if not isinstance(current, str) or not current:
        return error_response('Enter your current password.', 400, 'missing_current_password', field='current_password')
    if not isinstance(new, str):
        return error_response('Enter a new password.', 400, 'missing_new_password', field='new_password')
    problem = password_problem(new)
    if problem:
        return error_response(problem, 400, 'weak_password', field='new_password')

    conn = get_db_connection()
    try:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (g.user['id'],)).fetchone()
        now = _now()
        locked_until = _parse(user['locked_until'])
        if locked_until and now < locked_until:
            return error_response('This account is temporarily locked. Try again later.', 429, 'locked')
        if not user['password_hash'] or not check_password_hash(user['password_hash'], current):
            attempts = (user['failed_login_attempts'] or 0) + 1
            who = {'id': user['id'], 'name': user['name'], 'role': user['role']}
            if attempts >= MAX_FAILED_LOGINS:
                until = _fmt(now + LOCKOUT)
                conn.execute("UPDATE users SET failed_login_attempts = 0, locked_until = ? WHERE id = ?", (until, user['id']))
                audit.record(conn, 'LOGIN_LOCKED', f"{user['name']}'s account was locked after repeated wrong current "
                             "passwords while changing the password.", 'AUTH', actor=who,
                             entity_type='user', entity_id=user['id'], entity_label=user['username'])
                _notify_admins_of_lock(conn, user, until)
            else:
                conn.execute("UPDATE users SET failed_login_attempts = ? WHERE id = ?", (attempts, user['id']))
            conn.commit()
            return error_response('The current password is not correct.', 400, 'wrong_current_password',
                                  field='current_password')
        if hmac.compare_digest(current, new):
            return error_response('The new password must be different from the current one.', 400, 'same_password',
                                  field='new_password')
        conn.execute("""UPDATE users SET password_hash = ?, must_change_password = 0, password_changed_at = ?,
                        failed_login_attempts = 0, locked_until = NULL WHERE id = ?""",
                     (hash_password(new), _fmt(now), user['id']))
        revoke_sessions(conn, user['id'], keep_token_hash=g.get('session_token_hash'))
        audit.record(conn, 'PASSWORD_CHANGED', f"{user['name']} changed their own password.", 'AUTH',
                     entity_type='user', entity_id=user['id'], entity_label=user['username'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'message': 'Your password has been changed.'})
