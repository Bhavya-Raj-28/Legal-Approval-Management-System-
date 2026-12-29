"""
User and role management (Legal Manager) and the role / permission overview.

What a Legal Manager can do here
  * add an employee, optionally with a sign-in (username + one-time password);
  * edit name, e-mail, department, phone and role;
  * deactivate and reactivate accounts (nobody is ever deleted, so history keeps its names);
  * reset a password (a one-time password the person must change at the next sign-in) and
    unlock an account that was locked after failed sign-ins;
  * set up a sign-in for an employee who has none yet.

Safeguards enforced here (not only in the screen)
  * the last active Legal Manager can be neither demoted nor deactivated, and nobody can change
    their own role, deactivate themselves or reset their own password here (use "change password");
  * open approvals assigned to someone who is deactivated must be reassigned or explicitly
    unassigned in the same step, so no case is left with a person who can no longer work on it;
  * a role change, deactivation or password reset ends that person's sessions immediately;
  * passwords and hashes are never returned or written to the audit history; a one-time password
    is shown once, in the response to the reset or create request.

Every change is written to the audit history in the same transaction.
"""
import re
import sqlite3
from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request

import audit
from auth import (
    ACCESS_RULES, CASE_WORKERS, EXECUTIVE, MANAGER, MAX_USERNAME_LENGTH, PRIVILEGED, ROLES,
    generate_temporary_password, hash_password, password_problem, revoke_sessions,
)
from database import get_db_connection
from notifications import app_today, create_notifications

accounts_bp = Blueprint('accounts', __name__)

_EMAIL = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_USERNAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$')
_PHONE = re.compile(r'^[0-9+()\-\s.]{0,30}$')
DEFAULT_DEPARTMENT = 'Legal & Regulatory Compliance'
OPEN_ASSIGNMENT_SQL = "assigned_to_id = ? AND current_status NOT IN ('Approved', 'Rejected')"

ROLE_SUMMARY = {
    'Legal Manager': 'Supervises the legal team and administers the system: assigns work, signs off '
                     'reviews, verifies documents and dates, manages users and locations, and sees '
                     'the full audit history including sign-in and user-management events.',
    'Legal Executive': 'Handles assigned approvals: updates status, uploads documents, files renewals '
                       'and requests expedites. Can only change approvals assigned to them.',
}


def _now_text():
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def _error(message, status=400, code=None, **extra):
    body = {'error': message}
    if code:
        body['code'] = code
    body.update(extra)
    return jsonify(body), status


def _initials(name):
    return ''.join(part[0].upper() for part in name.split()[:2])


def _clean_text(data, field, label, required, max_len, errors, pattern=None, pattern_message=None):
    raw = data.get(field)
    if raw is None:
        if required:
            errors[field] = f'{label} is required.'
        return None
    if not isinstance(raw, str):
        errors[field] = f'{label} must be text.'
        return None
    value = raw.strip()
    if not value:
        if required:
            errors[field] = f'{label} is required.'
        return '' if not required else None
    if len(value) > max_len:
        errors[field] = f'{label} must be {max_len} characters or fewer.'
        return None
    if pattern is not None and not pattern.match(value):
        errors[field] = pattern_message
        return None
    return value


def _email_in_use(conn, email, except_id=None):
    row = conn.execute("SELECT id FROM users WHERE lower(email) = lower(?) AND id != ?", (email, except_id or 0)).fetchone()
    return row is not None


def _username_in_use(conn, username, except_id=None):
    row = conn.execute("SELECT id FROM users WHERE username = ? COLLATE NOCASE AND id != ?", (username, except_id or 0)).fetchone()
    return row is not None


def _active_manager_count(conn, excluding_id):
    return conn.execute(
        "SELECT COUNT(*) FROM users WHERE role = ? AND active = 1 AND id != ?",
        (MANAGER, excluding_id)).fetchone()[0]


def _actor():
    return {'id': g.user['id'], 'name': g.user['name'], 'role': g.user['role']}


# ----------------------------------------------------------------------------
# Listing and creating (called from the /api/users route in app.py)
# ----------------------------------------------------------------------------
def list_users(conn):
    """The user directory. Everyone signed in sees the people and their workload; a Legal Manager
    also sees the account state (username, last sign-in, locked, must change password)."""
    rows = conn.execute("""
        SELECT u.id, u.name, u.email, u.role, u.department, u.avatar, u.phone, u.active, u.created_at,
               u.username, u.last_login_at, u.locked_until, u.must_change_password, u.deactivated_at,
               u.password_hash IS NOT NULL AND u.password_hash != '' AS has_login,
               COUNT(a.id) AS active_assigned_count
        FROM users u
        LEFT JOIN approvals a ON u.id = a.assigned_to_id AND a.current_status NOT IN ('Approved', 'Rejected')
        GROUP BY u.id
        ORDER BY u.id ASC
    """).fetchall()
    from locations import attach_user_locations, ensure_location_schema, user_location_ids
    ensure_location_schema(conn)
    is_manager = g.user['role'] in PRIVILEGED
    now = _now_text()
    mine = user_location_ids(conn, g.user['id'], apply_city=False)
    out = []
    for r in rows:
        # Only people who share a location with the caller (plus the caller, and managers also
        # see accounts with no city yet so they can be assigned one).
        theirs = user_location_ids(conn, r['id'], apply_city=False)
        if r['id'] != g.user['id'] and not (theirs & mine) and not (is_manager and not theirs):
            continue
        item = {k: r[k] for k in ('id', 'name', 'email', 'role', 'department', 'avatar', 'phone', 'active',
                                  'created_at', 'active_assigned_count')}
        if is_manager:
            item.update({
                'username': r['username'], 'has_login': bool(r['has_login']), 'last_login_at': r['last_login_at'],
                'locked': bool(r['locked_until'] and r['locked_until'] > now),
                'must_change_password': bool(r['must_change_password']), 'deactivated_at': r['deactivated_at'],
            })
        attach_user_locations(conn, item)
        out.append(item)
    return out


def _validate_new_user(conn, data):
    errors = {}
    name = _clean_text(data, 'name', 'Name', True, 100, errors)
    email = _clean_text(data, 'email', 'Email', True, 254, errors, _EMAIL, 'Enter a valid email address.')
    department = _clean_text(data, 'department', 'Department', False, 100, errors) or DEFAULT_DEPARTMENT
    phone = _clean_text(data, 'phone', 'Phone', False, 30, errors, _PHONE, 'Phone may only contain digits, spaces and + ( ) - .') or ''
    role = data.get('role')
    if role not in ROLES:
        errors['role'] = f"Role must be one of: {', '.join(ROLES)}."
    username = None
    if data.get('username') not in (None, ''):
        username = _clean_text(data, 'username', 'Username', True, MAX_USERNAME_LENGTH, errors, _USERNAME,
                               'Username must be 3-64 characters: letters, digits, dot, dash or underscore.')
    if email and 'email' not in errors and _email_in_use(conn, email):
        errors['email'] = 'That email address is already used by another user.'
    if username and 'username' not in errors and _username_in_use(conn, username):
        errors['username'] = 'That username is already taken.'
    return {'name': name, 'email': email, 'department': department, 'phone': phone, 'role': role,
            'username': username}, errors


def create_user(conn, data):
    """Create an employee (Legal Manager). With a username the person also gets a sign-in with a
    one-time password, which is returned once. Returns a Flask response."""
    values, errors = _validate_new_user(conn, data)
    password = None
    if values['username']:
        password = data.get('password')
        if password in (None, ''):
            password = generate_temporary_password()
        else:
            problem = password_problem(password)
            if problem:
                errors['password'] = problem
    if errors:
        return _error('Please correct the highlighted fields.', 400, 'validation_error', field_errors=errors)

    try:
        cur = conn.execute("""
            INSERT INTO users (name, email, role, department, avatar, phone, username, password_hash,
                               must_change_password, password_changed_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
        """, (values['name'], values['email'], values['role'], values['department'], _initials(values['name']),
              values['phone'], values['username'], hash_password(password) if password else None,
              1 if password else 0, _now_text()))
    except sqlite3.IntegrityError:
        return _error('That email address or username is already in use.', 409, 'duplicate')
    user_id = cur.lastrowid
    audit.record(conn, 'USER_CREATED',
                 f"Added {values['name']} ({values['email']}) as {values['role']}"
                 + (f" with sign-in '{values['username']}'." if values['username'] else " (no sign-in yet)."),
                 'USER', entity_type='user', entity_id=user_id, entity_label=values['name'], new_value=values['role'])
    conn.commit()
    body = {'success': True, 'id': user_id, 'message': 'User added successfully'}
    if password:
        body.update({'username': values['username'], 'temporary_password': password, 'must_change_password': True})
    return jsonify(body), 201


# ----------------------------------------------------------------------------
# Helpers for the per-user admin routes
# ----------------------------------------------------------------------------
def _get_user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def _public(user_row, conn=None):
    body = {k: user_row[k] for k in ('id', 'name', 'email', 'role', 'department', 'phone', 'active')}
    if conn is not None:
        from locations import attach_user_locations, ensure_location_schema
        ensure_location_schema(conn)
        attach_user_locations(conn, body)
    return body


def _move_open_approvals(conn, user, data, why):
    """Reassign (reassign_to_id) or unassign (unassign: true) the approvals still open for `user`.
    Returns (moved count, None) or (None, error response) when the manager has not said what to do."""
    rows = conn.execute(f"SELECT id, approval_code, project_id, approval_type FROM approvals WHERE {OPEN_ASSIGNMENT_SQL}",
                        (user['id'],)).fetchall()
    if not rows:
        return 0, None
    target = None
    target_id = data.get('reassign_to_id')
    if target_id not in (None, ''):
        if not isinstance(target_id, int) or isinstance(target_id, bool) or target_id == user['id']:
            return None, _error('Choose another user to take over the open approvals.', 400, 'invalid_assignee')
        target = conn.execute("SELECT id, name, role, active FROM users WHERE id = ?", (target_id,)).fetchone()
        if target is None or target['active'] != 1 or target['role'] not in CASE_WORKERS:
            return None, _error('The new assignee must be an active Legal Manager or Legal Executive.',
                                400, 'invalid_assignee')
    elif data.get('unassign') is not True:
        return None, _error(
            f"{user['name']} still has {len(rows)} open approval(s). Reassign them to someone else, or choose to leave them unassigned.",
            409, 'open_approvals', open_approvals=len(rows))
    new_name = target['name'] if target else None
    for row in rows:
        conn.execute("""UPDATE approvals SET assigned_to_id = ?, assigned_to_name = ?, assigned_by_name = ?,
                        updated_at = CURRENT_TIMESTAMP WHERE id = ?""",
                     (target['id'] if target else None, new_name, g.user['name'], row['id']))
        conn.execute("""INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details,
                        old_value, new_value) VALUES (?, ?, ?, ?, 'ASSIGNMENT', ?, ?, ?)""",
                     (row['id'], row['project_id'], g.user['name'], g.user['role'],
                      f"Reassigned from '{user['name']}' to '{new_name or 'Unassigned'}' because {why}.",
                      user['name'], new_name or 'Unassigned'))
    if target:
        create_notifications(
            conn, None, None, f"{len(rows)} APPROVAL(S) REASSIGNED TO YOU",
            f"{len(rows)} open approval(s) were reassigned to you from {user['name']} by {g.user['name']} because {why}.",
            'INFO', [target['id']], today=app_today())
    return len(rows), None


def _guard_not_self(user, what):
    if user['id'] == g.user['id']:
        return _error(f'You cannot {what} your own account here.', 409, 'self_change')
    return None


# ----------------------------------------------------------------------------
# Routes
# ----------------------------------------------------------------------------
@accounts_bp.route('/api/users/<int:user_id>', methods=['PATCH'])
def update_user(user_id):
    data = request.get_json(silent=True) or {}
    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if user is None:
            return _error('User not found.', 404)
        errors = {}
        changes = {}
        for field, label, required, limit, pattern, message in (
                ('name', 'Name', True, 100, None, None),
                ('email', 'Email', True, 254, _EMAIL, 'Enter a valid email address.'),
                ('department', 'Department', True, 100, None, None),
                ('phone', 'Phone', False, 30, _PHONE, 'Phone may only contain digits, spaces and + ( ) - .')):
            if field in data:
                value = _clean_text(data, field, label, required, limit, errors, pattern, message)
                if field not in errors and value is not None and value != (user[field] or ''):
                    changes[field] = value
        if 'email' in changes and _email_in_use(conn, changes['email'], user_id):
            errors['email'] = 'That email address is already used by another user.'
        new_role = data.get('role') if 'role' in data else None
        if 'role' in data and new_role not in ROLES:
            errors['role'] = f"Role must be one of: {', '.join(ROLES)}."
        if errors:
            return _error('Please correct the highlighted fields.', 400, 'validation_error', field_errors=errors)
        role_changed = new_role is not None and new_role != user['role']
        location_ids = data.get('location_ids') if 'location_ids' in data else None
        if not changes and not role_changed and location_ids is None:
            if not any(f in data for f in ('name', 'email', 'department', 'phone', 'role', 'location_ids')):
                return _error('Nothing to change.', 400, 'no_changes')
            return jsonify({'success': True, 'message': 'No changes.', 'user': _public(user, conn)})

        moved = 0
        if role_changed:
            # Prefer last_manager over self_change so the last Legal Manager gets a clear reason.
            if user['role'] == MANAGER and user['active'] == 1 and _active_manager_count(conn, user_id) == 0:
                return _error('This is the only active Legal Manager, so the role cannot be changed.',
                              409, 'last_manager')
            denied = _guard_not_self(user, 'change the role of')
            if denied:
                return denied

        if changes:
            assignments = ', '.join(f"{f} = ?" for f in changes)
            conn.execute(f"UPDATE users SET {assignments}, updated_at = ? WHERE id = ?",
                         (*changes.values(), _now_text(), user_id))
            if 'name' in changes:
                conn.execute("UPDATE users SET avatar = ? WHERE id = ?", (_initials(changes['name']), user_id))
            audit.record(conn, 'USER_UPDATED',
                         f"Updated {user['name']}: " + '; '.join(
                             f"{f.replace('_', ' ')} '{user[f] or ''}' -> '{v}'" for f, v in changes.items()) + '.',
                         'USER', entity_type='user', entity_id=user_id, entity_label=user['name'])
        if role_changed:
            conn.execute("UPDATE users SET role = ?, updated_at = ? WHERE id = ?", (new_role, _now_text(), user_id))
            revoke_sessions(conn, user_id)
            audit.record(conn, 'USER_ROLE_CHANGED', f"Changed {user['name']}'s role from {user['role']} to {new_role}."
                         + (f" {moved} open approval(s) were reassigned." if moved else ''),
                         'USER', entity_type='user', entity_id=user_id, entity_label=user['name'],
                         old_value=user['role'], new_value=new_role)
            create_notifications(
                conn, None, None, 'YOUR ROLE WAS CHANGED',
                f"{g.user['name']} changed your role from {user['role']} to {new_role}. Sign in again to continue.",
                'WARNING', [user_id], today=app_today(), reminder_type='ACCOUNT', milestone='ROLE',
                dedupe_key=None)
        if location_ids is not None:
            from locations import assign_locations_as, ensure_location_schema
            ensure_location_schema(conn)
            if not isinstance(location_ids, list):
                return _error('location_ids must be a list of location ids.', 400, 'validation_error')
            try:
                assign_locations_as(conn, g.user['id'], user_id, location_ids)
            except PermissionError as exc:
                return _error(str(exc), 403, 'forbidden')
            except ValueError as exc:
                return _error(str(exc), 400, 'validation_error')
            audit.record(conn, 'USER_UPDATED',
                         f"Updated location assignments for {user['name']}.",
                         'USER', entity_type='user', entity_id=user_id, entity_label=user['name'])

        conn.commit()
        updated = _get_user(conn, user_id)
        return jsonify({'success': True, 'message': 'User updated successfully.', 'user': _public(updated, conn),
                        'reassigned': moved})
    finally:
        conn.close()


@accounts_bp.route('/api/users/<int:user_id>/deactivate', methods=['POST'])
def deactivate_user(user_id):
    data = request.get_json(silent=True) or {}
    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if user is None:
            return _error('User not found.', 404)
        denied = _guard_not_self(user, 'deactivate')
        if denied:
            return denied
        if user['active'] != 1:
            return _error(f"{user['name']} is already deactivated.", 409, 'already_inactive')
        if user['role'] == MANAGER and _active_manager_count(conn, user_id) == 0:
            return _error('This is the only active Legal Manager, so the account cannot be deactivated.',
                          409, 'last_manager')
        moved, failure = _move_open_approvals(conn, user, data, 'the account was deactivated')
        if failure:
            return failure
        conn.execute("UPDATE users SET active = 0, deactivated_at = ?, updated_at = ?, must_change_password = 0 WHERE id = ?",
                     (_now_text(), _now_text(), user_id))
        revoke_sessions(conn, user_id)
        audit.record(conn, 'USER_DEACTIVATED', f"Deactivated {user['name']} ({user['role']})."
                     + (f" {moved} open approval(s) were reassigned or unassigned." if moved else ''),
                     'USER', entity_type='user', entity_id=user_id, entity_label=user['name'],
                     old_value='Active', new_value='Inactive')
        conn.commit()
        return jsonify({'success': True, 'message': f"{user['name']} was deactivated.", 'reassigned': moved})
    finally:
        conn.close()


@accounts_bp.route('/api/users/<int:user_id>/activate', methods=['POST'])
def activate_user(user_id):
    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if user is None:
            return _error('User not found.', 404)
        if user['active'] == 1:
            return _error(f"{user['name']} is already active.", 409, 'already_active')
        conn.execute("""UPDATE users SET active = 1, deactivated_at = NULL, failed_login_attempts = 0,
                        locked_until = NULL, updated_at = ? WHERE id = ?""", (_now_text(), user_id))
        audit.record(conn, 'USER_REACTIVATED', f"Reactivated {user['name']} ({user['role']}).", 'USER',
                     entity_type='user', entity_id=user_id, entity_label=user['name'],
                     old_value='Inactive', new_value='Active')
        conn.commit()
        return jsonify({'success': True, 'message': f"{user['name']} was reactivated."})
    finally:
        conn.close()


@accounts_bp.route('/api/users/<int:user_id>/reset-password', methods=['POST'])
def reset_user_password(user_id):
    """Set a one-time password. For an employee with no sign-in yet a `username` is required and
    this creates the sign-in. The one-time password is returned here, once."""
    data = request.get_json(silent=True) or {}
    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if user is None:
            return _error('User not found.', 404)
        denied = _guard_not_self(user, 'reset the password of')
        if denied:
            return denied
        if user['active'] != 1:
            return _error('Reactivate this account before setting a password.', 409, 'inactive')
        errors = {}
        username = user['username']
        creating = not user['password_hash']
        if not username:
            username = _clean_text(data, 'username', 'Username', True, MAX_USERNAME_LENGTH, errors, _USERNAME,
                                   'Username must be 3-64 characters: letters, digits, dot, dash or underscore.')
            if username and 'username' not in errors and _username_in_use(conn, username, user_id):
                errors['username'] = 'That username is already taken.'
        password = data.get('password')
        if password in (None, ''):
            password = generate_temporary_password()
        else:
            problem = password_problem(password)
            if problem:
                errors['password'] = problem
        if errors:
            return _error('Please correct the highlighted fields.', 400, 'validation_error', field_errors=errors)
        conn.execute("""UPDATE users SET username = ?, password_hash = ?, must_change_password = 1,
                        failed_login_attempts = 0, locked_until = NULL, updated_at = ? WHERE id = ?""",
                     (username, hash_password(password), _now_text(), user_id))
        revoke_sessions(conn, user_id)
        audit.record(conn, 'LOGIN_CREATED' if creating else 'PASSWORD_RESET',
                     (f"Created a sign-in ('{username}') for {user['name']}." if creating
                      else f"Reset the password of {user['name']}; a new password is required at the next sign-in."),
                     'USER', entity_type='user', entity_id=user_id, entity_label=user['name'])
        conn.commit()
        return jsonify({'success': True, 'username': username, 'temporary_password': password,
                        'must_change_password': True, 'message': 'One-time password set. It is shown only once.'})
    finally:
        conn.close()


@accounts_bp.route('/api/users/<int:user_id>/unlock', methods=['POST'])
def unlock_user(user_id):
    conn = get_db_connection()
    try:
        user = _get_user(conn, user_id)
        if user is None:
            return _error('User not found.', 404)
        locked = bool(user['locked_until'] and user['locked_until'] > _now_text())
        if not locked and not user['failed_login_attempts']:
            return _error(f"{user['name']}'s account is not locked.", 409, 'not_locked')
        conn.execute("UPDATE users SET failed_login_attempts = 0, locked_until = NULL, updated_at = ? WHERE id = ?",
                     (_now_text(), user_id))
        audit.record(conn, 'USER_UNLOCKED', f"Unlocked {user['name']}'s account.", 'USER',
                     entity_type='user', entity_id=user_id, entity_label=user['name'])
        conn.commit()
        return jsonify({'success': True, 'message': f"{user['name']}'s account was unlocked."})
    finally:
        conn.close()


# ----------------------------------------------------------------------------
# Roles and permissions overview
# ----------------------------------------------------------------------------
# One row per capability shown in the permission table. `rules` are the ACCESS_RULES entries the
# row stands for; `roles` overrides them where a route narrows access further (the note says how).
CAPABILITIES = [
    ('Dashboard', 'View the dashboard', [('get_dashboard_stats', 'GET')], None, ''),
    ('Projects', 'View projects', [('manage_projects', 'GET'), ('project_details', 'GET'),
                                   ('project_cover', 'GET')], None, ''),
    ('Projects', 'Register and edit projects', [('manage_projects', 'POST'), ('project_details', 'PUT'),
                                               ('project_cover', 'POST'), ('project_cover', 'DELETE')], None, ''),
    ('Projects', 'Delete a project', [('project_details', 'DELETE')], None, ''),
    ('Approvals', 'View approvals, workflow, expedite and renewal information',
     [('manage_approvals', 'GET'), ('approval_detail', 'GET'), ('lifecycle.approval_workflow', 'GET'),
      ('lifecycle.approval_expedite', 'GET'), ('lifecycle.list_expedite_requests', 'GET'),
      ('lifecycle.approval_renewals', 'GET'), ('lifecycle.list_renewals', 'GET'),
      ('get_approval_catalog', 'GET'),
      ('chatbot.list_chatbot_approvals', 'GET'), ('chatbot.chatbot_approval_detail', 'GET'),
      ('chatbot.chatbot_context', 'GET'), ('chatbot.chatbot_ask', 'POST')], None,
     'Chatbot ask is grounded on scoped records only; Legal Executives only see assigned approvals in their locations.'),
    ('Approvals', 'Create an approval', [('manage_approvals', 'POST')], None, 'A Legal Executive creates approvals for themselves.'),
    ('Approvals', 'Edit details, change status, set priority',
     [('approval_detail', 'PUT'), ('update_approval_status', 'PATCH'), ('lifecycle.set_priority', 'PATCH')], None,
     'A Legal Executive: only approvals assigned to them.'),
    ('Approvals', 'Assign and reassign approvals', [('assign_approval', 'PATCH')], None, ''),
    ('Approvals', 'Internal review sign-off', [('internal_review', 'POST')], None, ''),
    ('Approvals', 'Request an expedite', [('lifecycle.approval_expedite', 'POST')], None,
     'A Legal Executive: only approvals assigned to them. A Legal Manager request is approved at once.'),
    ('Approvals', 'Approve or reject an expedite request', [('lifecycle.decide_expedite_request', 'PATCH')],
     {MANAGER}, 'The Legal Executive may cancel their own request.'),
    ('Approvals', 'File and run renewals',
     [('lifecycle.approval_renewals', 'POST'), ('lifecycle.update_renewal_status', 'PATCH')], None,
     'A Legal Executive: only approvals assigned to them.'),
    ('Approvals', 'Delete an approval', [('approval_detail', 'DELETE')], None, ''),
    ('Documents', 'View, preview and download documents',
     [('manage_documents', 'GET'), ('download_document', 'GET'), ('preview_document', 'GET'),
      ('preview_document_content', 'GET')], None, 'Every download is recorded in the audit history.'),
    ('Documents', 'Upload documents', [('manage_documents', 'POST')], None, 'A Legal Executive: only approvals assigned to them.'),
    ('Documents', 'Verify documents', [('verify_document', 'PATCH')], None, ''),
    ('Documents', 'View the required documents checklist', [('checklist.approval_checklist', 'GET')], None, ''),
    ('Documents', 'Add, mark and remove required documents on the checklist',
     [('checklist.approval_checklist', 'POST'), ('checklist.checklist_item', 'PATCH'),
      ('checklist.checklist_item', 'DELETE')], None, 'A Legal Executive: only approvals assigned to them.'),
    ('Documents', 'Delete documents', [('delete_document', 'DELETE')], None,
     'A Legal Executive: only documents they uploaded or that belong to their approvals.'),
    ('Deadlines', 'View deadlines and renewals', [('get_deadlines', 'GET')], None, ''),
    ('Deadlines', 'Record verified regulatory dates', [('add_verified_deadline', 'POST')],
     {MANAGER}, ''),
    ('Reports', 'View and export reports', [('get_reports_summary', 'GET'), ('export_csv_report', 'GET')],
     {MANAGER}, 'Legal Manager only. Every export is recorded in the audit history.'),
    ('Notifications', 'Own notifications: read, dismiss, preferences',
     [('get_notifications', 'GET'), ('mark_notification_read', 'PATCH'), ('mark_all_notifications_read', 'POST'),
      ('mark_notification_unread', 'PATCH'), ('dismiss_notification', 'DELETE'), ('clear_read_notifications', 'POST'),
      ('notification_preferences', 'GET'), ('notification_preferences', 'PUT')], None,
     'Everyone sees only their own notifications and settings.'),
    ('Notifications', 'Run the reminder check now', [('run_notification_check_now', 'POST')], None, ''),
    ('Users', 'View the user directory and roles', [('manage_users', 'GET'), ('accounts.list_roles', 'GET'),
                                                    ('get_authorities', 'GET'), ('list_locations', 'GET'),
                                                    ('user_locations', 'GET')], None,
     'Only a Legal Manager sees sign-in names, last sign-in and account state.'),
    ('Users', 'Add users, change roles, deactivate, reset passwords, unlock',
     [('manage_users', 'POST'), ('accounts.update_user', 'PATCH'), ('accounts.deactivate_user', 'POST'),
      ('accounts.activate_user', 'POST'), ('accounts.reset_user_password', 'POST'),
      ('accounts.unlock_user', 'POST'), ('user_locations', 'PUT')], None,
     'Location assignments control which project alerts a person receives.'),
    ('Account', 'Change own password', [('auth.change_password', 'POST')], None, ''),
    ('Account', 'Complete first-time onboarding', [('auth.complete_onboarding', 'POST')], None,
     'Shown once after Gmail registration until profile details are saved.'),
    ('Audit', 'View and export the audit history', [('audit.list_audit', 'GET'), ('audit.export_audit', 'GET')], None,
     'A Legal Manager sees the complete history, including sign-in and user-management events.'),
]


def permission_matrix():
    rows = []
    for group, label, rules, roles_override, note in CAPABILITIES:
        if roles_override is not None:
            allowed = set(roles_override)
        else:
            allowed = set(ROLES)
            for rule in rules:
                allowed &= set(ACCESS_RULES[rule])
        rows.append({'group': group, 'capability': label, 'note': note,
                     'roles': {role: role in allowed for role in ROLES}})
    return rows


@accounts_bp.route('/api/roles', methods=['GET'])
def list_roles():
    conn = get_db_connection()
    try:
        counts = {r['role']: r['n'] for r in conn.execute(
            "SELECT role, COUNT(*) AS n FROM users WHERE active = 1 GROUP BY role")}
    finally:
        conn.close()
    return jsonify({
        'roles': [{'name': role, 'description': ROLE_SUMMARY[role], 'active_users': counts.get(role, 0)} for role in ROLES],
        'permissions': permission_matrix(),
    })
