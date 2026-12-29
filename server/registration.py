"""
Self-registration with a Gmail address, email verification, and first-login onboarding.

Self-serve accounts may register as Legal Executive or Legal Manager.
The person must verify the Gmail inbox before they can sign in, then complete a short
onboarding before the main application opens.
"""
import hashlib
import hmac
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from flask import g, jsonify, request

import audit
from auth import (
    EXECUTIVE, MANAGER, MAX_USERNAME_LENGTH, error_response, hash_password,
    password_problem, serialize_user,
)

# Roles that may self-register with Gmail.
SELF_REGISTER_ROLES = (EXECUTIVE, MANAGER)
ROLE_DEPARTMENTS = {
    EXECUTIVE: 'Legal & Regulatory Compliance',
    MANAGER: 'Municipal & Statutory Sanctions',
}
from database import get_db_connection
from mail import mail_configured, send_email

log = logging.getLogger('cscd.registration')

_EMAIL = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_GMAIL = re.compile(r'^[^@\s]+@(gmail|googlemail)\.com$', re.I)
_USERNAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$')
_PHONE = re.compile(r'^[0-9+()\-\s.]{0,30}$')
DEFAULT_DEPARTMENT = 'Legal & Regulatory Compliance'
CODE_TTL = timedelta(minutes=30)
CODE_MAX_ATTEMPTS = 5
RESEND_COOLDOWN = timedelta(seconds=60)


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _fmt(moment):
    return moment.strftime('%Y-%m-%d %H:%M:%S')


def _parse(text):
    try:
        return datetime.strptime(text, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _initials(name):
    return ''.join(part[0].upper() for part in name.split()[:2]) or 'U'


def _hash_code(code):
    return hashlib.sha256(code.encode('utf-8')).hexdigest()


def _clean(data, field, label, required, max_len, errors, pattern=None, pattern_message=None):
    value = data.get(field)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            errors[field] = f'{label} is required.'
        return None
    if not isinstance(value, str):
        errors[field] = f'{label} must be text.'
        return None
    value = value.strip()
    if len(value) > max_len:
        errors[field] = f'{label} must be at most {max_len} characters.'
        return None
    if pattern and not pattern.match(value):
        errors[field] = pattern_message or f'{label} is not valid.'
        return None
    return value


def _expose_codes():
    return os.environ.get('CSCD_EXPOSE_VERIFICATION_CODE', '').strip().lower() in ('yes', 'true', '1')


def _issue_verification_code(conn, user_id, email, name):
    """Create a fresh 6-digit code, email it, and store only its hash.

    Returns (ok, error_message, code_or_None). The plain code is only returned when SMTP is
    off or CSCD_EXPOSE_VERIFICATION_CODE=yes (tests / local debugging).
    """
    now = _now()
    latest = conn.execute(
        "SELECT created_at FROM email_verifications WHERE user_id = ? AND purpose = 'register' "
        "AND consumed_at IS NULL ORDER BY id DESC LIMIT 1",
        (user_id,)).fetchone()
    if latest:
        created = _parse(latest['created_at'])
        if created and now - created < RESEND_COOLDOWN:
            wait = int((RESEND_COOLDOWN - (now - created)).total_seconds()) + 1
            return False, f"Please wait {wait} {'second' if wait == 1 else 'seconds'} before requesting another code.", None

    conn.execute("DELETE FROM email_verifications WHERE user_id = ? AND purpose = 'register' AND consumed_at IS NULL",
                 (user_id,))
    code = f'{secrets.randbelow(1_000_000):06d}'
    conn.execute(
        "INSERT INTO email_verifications (user_id, code_hash, purpose, attempts, expires_at, created_at) "
        "VALUES (?, ?, 'register', 0, ?, ?)",
        (user_id, _hash_code(code), _fmt(now + CODE_TTL), _fmt(now)))

    reveal = (not mail_configured()) or _expose_codes()
    if not mail_configured():
        log.warning('SMTP is disabled; verification code for user_id=%s is %s (not emailed).', user_id, code)
        return True, None, (code if reveal else None)

    body = (
        f"Hi {name},\n\n"
        f"Your My Home Group Legal Approval Management System verification code is:\n\n"
        f"    {code}\n\n"
        f"It expires in {int(CODE_TTL.total_seconds() // 60)} minutes. If you did not create an account, "
        f"you can ignore this email.\n\n"
        f"My Home Group – Legal Department\n"
    )
    error = send_email(email, '[Legal Approvals] Verify your Gmail address', body, receiver_name=name)
    if error:
        log.warning('Could not send verification email to %s: %s', email, error)
        return False, 'We could not send the verification email. Check the mail settings and try again.', None
    log.info('Verification email queued/sent to %s for user_id=%s.', email, user_id)
    return True, None, (code if reveal else None)


def register_account():
    """POST /api/auth/register — create a Legal Manager or Legal Executive account
    awaiting Gmail verification."""
    data = request.get_json(silent=True) or {}
    errors = {}
    name = _clean(data, 'name', 'Full name', True, 100, errors)
    email = _clean(data, 'email', 'Gmail address', True, 254, errors, _EMAIL, 'Enter a valid email address.')
    username = _clean(data, 'username', 'Username', True, MAX_USERNAME_LENGTH, errors, _USERNAME,
                      'Username must be 3–64 characters: letters, numbers, . _ -')
    phone = _clean(data, 'phone', 'Phone', False, 30, errors, _PHONE,
                   'Phone may only contain digits, spaces and + ( ) - .') or ''
    role = data.get('role') if isinstance(data.get('role'), str) else EXECUTIVE
    role = role.strip() if isinstance(role, str) else EXECUTIVE
    password = data.get('password')
    confirm = data.get('confirm_password')

    if email and not _GMAIL.match(email):
        errors['email'] = 'Use a Gmail address (@gmail.com).'
    if role not in SELF_REGISTER_ROLES:
        errors['role'] = 'Choose Legal Executive or Legal Manager.'
    from locations import CITY_CODES, grant_cities
    city = str(data.get('city') or '').strip().upper()
    if city not in CITY_CODES:
        errors['city'] = 'Choose the location you work in (Hyderabad or Bangalore).'
    if not isinstance(password, str) or not password:
        errors['password'] = 'Enter a password.'
    else:
        problem = password_problem(password)
        if problem:
            errors['password'] = problem
    if isinstance(password, str) and password and password != confirm:
        errors['confirm_password'] = 'The password and confirmation do not match.'

    if errors:
        return jsonify({'error': 'Please correct the highlighted fields.', 'fields': errors}), 400

    department = ROLE_DEPARTMENTS.get(role, DEFAULT_DEPARTMENT)
    conn = get_db_connection()
    try:
        if conn.execute("SELECT id FROM users WHERE lower(email) = lower(?)", (email,)).fetchone():
            return error_response('An account with that Gmail address already exists. Sign in instead.', 409,
                                  'email_taken', field='email')
        if conn.execute("SELECT id FROM users WHERE username = ? COLLATE NOCASE", (username,)).fetchone():
            return error_response('That username is already taken.', 409, 'username_taken', field='username')

        now = _fmt(_now())
        cur = conn.execute("""
            INSERT INTO users (name, email, role, department, avatar, phone, username, password_hash,
                               active, must_change_password, email_verified, onboarding_completed,
                               password_changed_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 0, 0, 0, ?, ?)
        """, (name, email.lower(), role, department, _initials(name), phone, username,
              hash_password(password), now, now))
        user_id = cur.lastrowid
        # The chosen location is stored once and scopes everything the person sees at every sign-in.
        grant_cities(conn, user_id, [city])
        ok, mail_error, debug_code = _issue_verification_code(conn, user_id, email.lower(), name)
        if not ok and mail_error and 'wait' not in mail_error.lower():
            # Roll back the new account if we could not deliver the first code at all.
            conn.rollback()
            return error_response(mail_error, 502, 'email_send_failed')
        audit.record(conn, 'USER_REGISTERED',
                     f"{name} self-registered as {role} in {city.title()} ({email.lower()}).",
                     'USER', actor={'id': user_id, 'name': name, 'role': role},
                     entity_type='user', entity_id=user_id, entity_label=username)
        conn.commit()
    finally:
        conn.close()

    body = {
        'success': True,
        'message': 'Account created. Enter the verification code we sent to your Gmail.',
        'email': email.lower(),
        'username': username,
        'role': role,
        'city': city,
        'requires_verification': True,
    }
    if debug_code:
        body['debug_verification_code'] = debug_code
    return jsonify(body), 201


def verify_email():
    """POST /api/auth/verify-email — confirm the 6-digit code emailed to the Gmail inbox."""
    data = request.get_json(silent=True) or {}
    email = data.get('email')
    code = data.get('code')
    if not isinstance(email, str) or not email.strip():
        return error_response('Enter the Gmail address you registered with.', 400, 'missing_email', field='email')
    if not isinstance(code, str) or not re.fullmatch(r'\d{6}', code.strip()):
        return error_response('Enter the 6-digit verification code.', 400, 'invalid_code', field='code')
    email = email.strip().lower()
    code = code.strip()

    conn = get_db_connection()
    try:
        user = conn.execute("SELECT * FROM users WHERE lower(email) = ?", (email,)).fetchone()
        if user is None:
            return error_response('No pending registration was found for that address.', 404, 'not_found')
        if int(user['email_verified'] or 0) == 1:
            return jsonify({'success': True, 'message': 'This email is already verified. You can sign in.',
                            'already_verified': True})

        row = conn.execute(
            "SELECT * FROM email_verifications WHERE user_id = ? AND purpose = 'register' "
            "AND consumed_at IS NULL ORDER BY id DESC LIMIT 1",
            (user['id'],)).fetchone()
        if row is None:
            return error_response('No active verification code. Request a new one.', 400, 'no_code')
        expires = _parse(row['expires_at'])
        if expires is None or _now() >= expires:
            return error_response('That code has expired. Request a new one.', 400, 'code_expired')
        if (row['attempts'] or 0) >= CODE_MAX_ATTEMPTS:
            return error_response('Too many incorrect attempts. Request a new code.', 429, 'code_locked')

        if not hmac.compare_digest(row['code_hash'], _hash_code(code)):
            conn.execute("UPDATE email_verifications SET attempts = attempts + 1 WHERE id = ?", (row['id'],))
            conn.commit()
            return error_response('That verification code is not correct.', 400, 'wrong_code', field='code')

        now = _fmt(_now())
        conn.execute("UPDATE users SET email_verified = 1, updated_at = ? WHERE id = ?", (now, user['id']))
        conn.execute("UPDATE email_verifications SET consumed_at = ? WHERE id = ?", (now, row['id']))
        audit.record(conn, 'EMAIL_VERIFIED', f"{user['name']} verified their Gmail address.",
                     'USER', actor={'id': user['id'], 'name': user['name'], 'role': user['role']},
                     entity_type='user', entity_id=user['id'], entity_label=user['username'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'message': 'Email verified. You can sign in and finish onboarding.'})


def resend_verification():
    """POST /api/auth/resend-verification — send a new code to a still-unverified account."""
    data = request.get_json(silent=True) or {}
    email = data.get('email')
    if not isinstance(email, str) or not email.strip():
        return error_response('Enter the Gmail address you registered with.', 400, 'missing_email', field='email')
    email = email.strip().lower()

    conn = get_db_connection()
    try:
        user = conn.execute("SELECT * FROM users WHERE lower(email) = ?", (email,)).fetchone()
        # Same response whether or not the address exists, so this cannot be used to probe accounts.
        if user is None or int(user['email_verified'] or 0) == 1:
            return jsonify({'success': True,
                            'message': 'If that address still needs verification, a new code has been sent.'})
        ok, mail_error, debug_code = _issue_verification_code(conn, user['id'], email, user['name'])
        if not ok:
            conn.commit()
            return error_response(mail_error or 'Could not send the email.',
                                  429 if 'wait' in (mail_error or '').lower() else 502, 'email_send_failed')
        conn.commit()
        payload = {'success': True, 'message': 'If that address still needs verification, a new code has been sent.'}
        if debug_code:
            payload['debug_verification_code'] = debug_code
        return jsonify(payload)
    finally:
        conn.close()


def complete_onboarding():
    """POST /api/auth/complete-onboarding — save optional profile fields and mark onboarding done."""
    data = request.get_json(silent=True) or {}
    errors = {}
    phone = _clean(data, 'phone', 'Phone', False, 30, errors, _PHONE,
                   'Phone may only contain digits, spaces and + ( ) - .')
    department = _clean(data, 'department', 'Department', False, 100, errors)
    if errors:
        return jsonify({'error': 'Please correct the highlighted fields.', 'fields': errors}), 400

    conn = get_db_connection()
    try:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (g.user['id'],)).fetchone()
        if int(user['onboarding_completed'] or 0) == 1:
            return jsonify({'success': True, 'user': serialize_user(user), 'message': 'Onboarding already completed.'})
        now = _fmt(_now())
        fields = ['onboarding_completed = 1', 'updated_at = ?']
        params = [now]
        if phone is not None:
            fields.append('phone = ?')
            params.append(phone)
        if department is not None:
            fields.append('department = ?')
            params.append(department or DEFAULT_DEPARTMENT)
        params.append(user['id'])
        conn.execute(f"UPDATE users SET {', '.join(fields)} WHERE id = ?", params)
        audit.record(conn, 'ONBOARDING_COMPLETED', f"{user['name']} completed onboarding.",
                     'USER', entity_type='user', entity_id=user['id'], entity_label=user['username'])
        conn.commit()
        refreshed = conn.execute("SELECT * FROM users WHERE id = ?", (user['id'],)).fetchone()
    finally:
        conn.close()
    return jsonify({'success': True, 'user': serialize_user(refreshed),
                    'message': 'Welcome aboard. Your workspace is ready.'})
