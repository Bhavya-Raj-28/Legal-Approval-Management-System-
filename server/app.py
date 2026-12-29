"""
Flask REST API and Application Server for Legal Approval Management System.
Provides endpoints for Dashboard Analytics, Project Management, Statutory Approvals,
ServiceNow-style Workflows, Document Repository, Deadlines & Renewals, and Reports.
"""
import os
import csv
import io
import json
import re
import shutil
import sqlite3
import uuid
from datetime import datetime, date, timedelta
from pathlib import Path
from dotenv import load_dotenv
# Load EMAIL / PASSWORD (and other secrets) from the project-root .env before anything else reads them.
_SERVER_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _SERVER_DIR.parent
_CLIENT_DIR = _PROJECT_ROOT / 'client'
load_dotenv(_PROJECT_ROOT / '.env')
from werkzeug.utils import secure_filename
from flask import Flask, request, jsonify, render_template, send_from_directory, Response, send_file, g
from database import (
    ConfigurationError, get_db_connection, get_db_path, get_upload_folder, init_db,
    protected_database_reason,
)
from auth import CASE_WORKERS as CASE_WORKERS_ROLES, EXECUTIVE, ROLES, deny_unless_assignee, forbidden, init_auth, is_privileged
from notifications import (
    app_today, approval_recipients, create_notifications, decision_maker_ids, load_users,
    parse_run_time, run_notification_check, start_scheduler,
)
import accounts
import audit
import mail
import reporting
import workflow
from accounts import accounts_bp
from audit import audit_bp
from database import NOTIFICATION_CATEGORIES, notification_category_sql
from lifecycle import expedite_requests_for, lifecycle_bp, renewals_for
from chatbot import chatbot_bp

# The database and uploads locations must be configured explicitly (CSCD_DATABASE_PATH and
# CSCD_UPLOAD_FOLDER). There is no default, so the application never silently falls back to
# the original legal_approvals.db or the project's uploads folder. Checked before anything is
# created or opened.
try:
    _DATABASE_PATH = get_db_path()
    _UPLOAD_FOLDER = get_upload_folder()
except ConfigurationError as exc:
    raise SystemExit(f'Refusing to start: {exc}')

# Login needs the authentication tables and columns, which can only be added to a database this
# application is allowed to modify. The existing legal_approvals.db (and anything inside OneDrive)
# is protected, so the application refuses to run against it during the local testing phase.
_protected_reason = protected_database_reason(_DATABASE_PATH)
if _protected_reason:
    raise SystemExit(
        f'Refusing to start: {_protected_reason} Login requires schema changes, and that database '
        'must not be modified. Point CSCD_DATABASE_PATH at the development database '
        '(or a production path such as /var/lib/cscd/legal_approvals.db) instead.'
    )

app = Flask(
    __name__,
    static_folder=str(_CLIENT_DIR / 'static'),
    template_folder=str(_CLIENT_DIR / 'templates'),
)
app.config['UPLOAD_FOLDER'] = _UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50 MB max limit

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(os.path.dirname(_DATABASE_PATH), exist_ok=True)

# Authentication, server-side sessions and role-based access rules (see auth.py).
# Every /api/ route requires a signed-in user and a matching entry in auth.ACCESS_RULES.
init_auth(app)
from location_guard import init_location_guard  # noqa: E402
init_location_guard(app)   # must run after the authentication gate
app.register_blueprint(lifecycle_bp)
app.register_blueprint(accounts_bp)
app.register_blueprint(audit_bp)
app.register_blueprint(chatbot_bp)
from checklist import checklist_bp, checklist_payload, ensure_checklist_schema  # noqa: E402
app.register_blueprint(checklist_bp)

# Automatic expiry and priority escalation are date driven. They run in the daily scheduler (at
# server start and every day), from the "run check" action and from run_notifications.py, never
# as a side effect of reading data: GET requests do not change anything. Creating or editing an
# approval, changing its status or a regulatory date recalculates that approval's priority at once.

# The application's current date as 'YYYY-MM-DD'. It is the real local date unless CSCD_TODAY pins
# it (used by the tests, and to try the dashboard and reminders as of another day).
def today_str():
    return app_today().isoformat()

# Fail at startup, not on the first request, if the date or schedule settings are malformed.
try:
    app_today()
    parse_run_time(os.environ.get('CSCD_NOTIFY_TIME', '07:00'))
except ValueError as exc:
    raise SystemExit(f'Refusing to start: {exc}')

# ----------------------------------------------------------------------------
# Date handling
# Dates are stored as 'YYYY-MM-DD' text. Optional dates may be missing (NULL), empty, or
# malformed in existing records. Reads treat anything that is not a valid calendar date as
# "no date" instead of failing; the stored values themselves are never rewritten.
# ----------------------------------------------------------------------------
_ISO_DATE_RE = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')

def parse_iso_date(value):
    """Returns a datetime for a valid 'YYYY-MM-DD' string, or None for NULL, empty or invalid values."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not _ISO_DATE_RE.match(text):
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return None

def sql_date(column):
    """SQL expression that is the column's date ('YYYY-MM-DD') when it holds a valid calendar
    date, and NULL when it is NULL, empty or malformed. Comparisons against NULL are never
    true, so bad values are simply ignored by deadline, overdue and renewal logic."""
    return (f"date(CASE WHEN TRIM({column}) GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' "
            f"THEN TRIM({column}) END)")

def clean_optional_dates(data, fields):
    """Validates optional date fields in a request body.
    Returns ({field: 'YYYY-MM-DD' or None}, None), or (None, error message) for an invalid value.
    NULL and empty strings both become None."""
    cleaned = {}
    for field in fields:
        raw = data.get(field)
        if raw is None or (isinstance(raw, str) and raw.strip() == ''):
            cleaned[field] = None
            continue
        parsed = parse_iso_date(raw)
        if parsed is None:
            return None, f"Invalid date for '{field}': {raw!r}. Use the format YYYY-MM-DD."
        cleaned[field] = parsed.strftime("%Y-%m-%d")
    return cleaned, None


def clean_lead_period(data, *, required_when_renewal=False):
    """Validate authority_lead_period / authority_lead_unit from a request body.
    Returns ((period_or_None, unit), None) or (None, error message).
    When the lead fields are omitted entirely, returns (None, None) so PUT can leave them unchanged."""
    if 'authority_lead_period' not in data and 'authority_lead_unit' not in data:
        if required_when_renewal:
            return (workflow.DEFAULT_LEAD_PERIOD, workflow.DEFAULT_LEAD_UNIT), None
        return None, None
    parsed, err = workflow.parse_lead_period(data.get('authority_lead_period'), data.get('authority_lead_unit'))
    if err:
        return None, err
    period, unit = parsed
    if period is None and required_when_renewal:
        return (workflow.DEFAULT_LEAD_PERIOD, unit), None
    return (period, unit), None


def resolve_renewal_due(dates, lead_period, lead_unit, renewal_required):
    """If renewal is tracked, validity is set, and renewal_due_date was left blank, fill the
    recommended due date from validity expiry minus the authority lead period."""
    if not renewal_required:
        return dates.get('renewal_due_date')
    if dates.get('renewal_due_date'):
        return dates['renewal_due_date']
    return workflow.recommended_renewal_due_date(
        dates.get('validity_expiry_date'), lead_period, lead_unit)

_DEADLINE_A = sql_date('a.official_deadline')  # official deadline of an aliased approvals row `a`

def assignee_problem(user_row):
    """Why this user row cannot be given an approval, or None. Only active Legal Managers
    and Legal Executives can work on approvals."""
    if user_row is None:
        return 'Invalid user ID'
    if user_row['active'] != 1:
        return f"{user_row['name']} is deactivated and cannot be assigned approvals."
    if user_row['role'] not in CASE_WORKERS_ROLES:
        return f"{user_row['name']} has role {user_row['role']!r} and cannot be assigned approvals."
    return None

def row_to_dict(row):
    return dict(row) if row else None

def rows_to_list(rows):
    return [dict(r) for r in rows]

# ============================================================================
# 1. DASHBOARD & OVERVIEW APIS
# ============================================================================

OPEN_STATUSES = ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required')
_OPEN_IN = ', '.join(f"'{s}'" for s in OPEN_STATUSES)
# Not yet filed with the authority: the only approvals whose official deadline can be missed.
_UNFILED_IN = ', '.join(f"'{s}'" for s in workflow.PRE_SUBMISSION_STATUSES)
AT_AUTHORITY_STATUSES = ('Submitted', 'Under Review', 'Clarification Required')


def _shift_day(day, days):
    return (datetime.strptime(day, '%Y-%m-%d') + timedelta(days=days)).strftime('%Y-%m-%d')


def _months_back(day, count):
    """The last `count` calendar months ending with the month of `day`, oldest first ('YYYY-MM')."""
    year, month = int(day[:4]), int(day[5:7])
    months = []
    for _ in range(count):
        months.append(f'{year:04d}-{month:02d}')
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return months[::-1]


def location_scope_projects(conn, alias='p'):
    """AND-clause + params limiting projects (alias) to the signed-in user's locations / city."""
    from locations import ensure_location_schema, projects_location_clause
    ensure_location_schema(conn)
    return projects_location_clause(conn, g.user['id'], g.user['role'], alias=alias)


def location_scope_approvals(conn, alias='a'):
    """AND-clause + params limiting approvals (alias) to the signed-in user's locations / city."""
    from locations import approval_location_clause, ensure_location_schema
    ensure_location_schema(conn)
    return approval_location_clause(conn, g.user['id'], g.user['role'], alias=alias)


def _project_city_choice(conn, data):
    """City for a new project location: the one sent, else the user's only city, else the header
    toggle. None lets the location name decide."""
    from locations import CITY_CODES, requested_city, user_city_codes
    city = str((data or {}).get('city') or '').strip().upper()
    if city in CITY_CODES:
        return city
    held = user_city_codes(conn, g.user['id'])
    if len(held) == 1:
        return held[0]
    return requested_city()


def _project_in_own_scope(conn, project_id):
    from locations import user_may_receive_for_project
    return user_may_receive_for_project(conn, g.user['id'], g.user['role'], project_id)


def _executive_dashboard_scope(cursor, user_id, role, alias='a'):
    """AND-clause limiting dashboard rows to the user's locations; Legal Executives are further
    limited to approvals assigned to them. Returns (clause, params)."""
    conn = cursor.connection
    loc_sql, loc_params = location_scope_approvals(conn, alias)
    if role != EXECUTIVE:
        return loc_sql, loc_params
    from assignees import approvals_for_user_sql, ensure_assignee_schema
    ensure_assignee_schema(conn)
    assignee = approvals_for_user_sql(alias)
    return f' AND {assignee}{loc_sql}', [user_id, user_id, *loc_params]


def dashboard_insights(cursor, today, user_id, role):
    """The additional dashboard figures: priority and deadline mix, how long approvals have been
    waiting at the authority, who holds how much work, the six-month trend and the signed-in
    user's own queue. Counts only open approvals unless stated; dates that are missing or
    malformed are ignored, as everywhere else.

    Legal Executives only see figures for approvals assigned to them and inside their assigned
    locations. Workload-by-person is omitted for them; the six-month trend is their own activity."""
    def scalar(sql, params=()):
        return cursor.execute(sql, params).fetchone()[0] or 0

    scope_sql, scope_params = _executive_dashboard_scope(cursor, user_id, role, alias='a')
    is_exec = role == EXECUTIVE

    deadline = sql_date('official_deadline')
    d7, d15, d30 = _shift_day(today, 7), _shift_day(today, 15), _shift_day(today, 30)

    def scoped_count(where_sql, params=()):
        return scalar(f"SELECT COUNT(*) FROM approvals a WHERE {where_sql}{scope_sql}", (*params, *scope_params))

    extra_kpis = {
        'critical_approvals': scoped_count(f"priority = 'Critical' AND current_status IN ({_OPEN_IN})"),
        'escalated_approvals': scoped_count(f"priority_reason IS NOT NULL AND current_status IN ({_OPEN_IN})"),
        'expedited_approvals': scoped_count(f"expedited = 1 AND current_status IN ({_OPEN_IN})"),
        'pending_expedite_requests': (
            scalar("SELECT COUNT(*) FROM expedite_requests WHERE status = 'Pending' AND requested_by_id = ?", (user_id,))
            if is_exec else
            scalar(f"""SELECT COUNT(*) FROM expedite_requests e JOIN approvals a ON a.id = e.approval_id
                       WHERE e.status = 'Pending'{scope_sql}""", scope_params)
        ),
        'active_renewals': scalar(
            f"""SELECT COUNT(*) FROM renewals r JOIN approvals a ON a.id = r.approval_id
                WHERE r.status IN ('Initiated', 'Submitted', 'Under Review', 'Clarification Required')
                {scope_sql}""", scope_params),
        'unassigned_open': 0 if is_exec else scalar(
            f"SELECT COUNT(*) FROM approvals a WHERE assigned_to_id IS NULL AND current_status IN ({_OPEN_IN}){scope_sql}",
            scope_params),
        'expired_approvals': scoped_count("current_status = 'Expired'"),
    }

    priority_distribution = {
        p: scoped_count(f"priority = ? AND current_status IN ({_OPEN_IN})", (p,))
        for p in ('Critical', 'High', 'Medium', 'Low')
    }

    b = cursor.execute(f"""
        SELECT
            SUM(CASE WHEN {deadline} < ? THEN 1 ELSE 0 END) AS overdue,
            SUM(CASE WHEN {deadline} >= ? AND {deadline} <= ? THEN 1 ELSE 0 END) AS within_7,
            SUM(CASE WHEN {deadline} > ? AND {deadline} <= ? THEN 1 ELSE 0 END) AS within_15,
            SUM(CASE WHEN {deadline} > ? AND {deadline} <= ? THEN 1 ELSE 0 END) AS within_30,
            SUM(CASE WHEN {deadline} > ? THEN 1 ELSE 0 END) AS later,
            SUM(CASE WHEN {deadline} IS NULL THEN 1 ELSE 0 END) AS no_date
        FROM approvals a WHERE current_status IN ({_UNFILED_IN}){scope_sql}
    """, (today, today, d7, d7, d15, d15, d30, d30, *scope_params)).fetchone()
    deadline_buckets = {k: b[k] or 0 for k in ('overdue', 'within_7', 'within_15', 'within_30', 'later', 'no_date')}

    submitted = sql_date('submission_date')
    at_auth = ', '.join(repr(s) for s in AT_AUTHORITY_STATUSES)
    ageing_row = cursor.execute(f"""
        SELECT
            SUM(CASE WHEN julianday(?) - julianday({submitted}) <= 15 THEN 1 ELSE 0 END) AS d0_15,
            SUM(CASE WHEN julianday(?) - julianday({submitted}) > 15 AND julianday(?) - julianday({submitted}) <= 30 THEN 1 ELSE 0 END) AS d16_30,
            SUM(CASE WHEN julianday(?) - julianday({submitted}) > 30 AND julianday(?) - julianday({submitted}) <= 60 THEN 1 ELSE 0 END) AS d31_60,
            SUM(CASE WHEN julianday(?) - julianday({submitted}) > 60 THEN 1 ELSE 0 END) AS d60_plus,
            SUM(CASE WHEN {submitted} IS NULL THEN 1 ELSE 0 END) AS no_date
        FROM approvals a WHERE current_status IN ({at_auth}){scope_sql}
    """, (*(today,) * 6, *scope_params)).fetchone()
    waiting_at_authority = {k: ageing_row[k] or 0 for k in ('d0_15', 'd16_30', 'd31_60', 'd60_plus', 'no_date')}

    # Team workload is for managers / admins only — executives must not see others' queues.
    if is_exec:
        workload = []
    else:
        workload = [dict(r) for r in cursor.execute(f"""
            SELECT u.id, u.name, u.role, COUNT(a.id) AS open_count,
                   SUM(CASE WHEN {sql_date('a.official_deadline')} < ? AND a.current_status IN ({_UNFILED_IN}) THEN 1 ELSE 0 END) AS overdue_count,
                   SUM(CASE WHEN a.priority = 'Critical' THEN 1 ELSE 0 END) AS critical_count
            FROM users u JOIN approvals a ON a.assigned_to_id = u.id AND a.current_status IN ({_OPEN_IN})
            WHERE u.active = 1{scope_sql}
            GROUP BY u.id ORDER BY open_count DESC, u.name
        """, (today, *scope_params)).fetchall()]
        for row in workload:
            row['overdue_count'] = row['overdue_count'] or 0
            row['critical_count'] = row['critical_count'] or 0

    # Six-month trend: org-wide for managers/admins; the executive's own activity only.
    actor_name = None
    if is_exec:
        row = cursor.execute("SELECT name FROM users WHERE id = ?", (user_id,)).fetchone()
        actor_name = row['name'] if row else None
    months = _months_back(today, 6)
    trend = []
    for month in months:
        if actor_name is not None:
            trend.append({
                'month': month,
                'registered': scalar(
                    "SELECT COUNT(*) FROM activity_logs WHERE action_type = 'RECORD_CREATED' AND approval_id IS NOT NULL "
                    "AND substr(created_at, 1, 7) = ? AND user_name = ?", (month, actor_name)),
                'approved': scalar(
                    "SELECT COUNT(*) FROM activity_logs WHERE action_type = 'STATUS_CHANGE' AND new_value = 'Approved' "
                    "AND substr(created_at, 1, 7) = ? AND user_name = ?", (month, actor_name)),
            })
        else:
            trend.append({
                'month': month,
                'registered': scalar(
                    "SELECT COUNT(*) FROM activity_logs act JOIN approvals a ON a.id = act.approval_id "
                    f"WHERE act.action_type = 'RECORD_CREATED' AND substr(act.created_at, 1, 7) = ?{scope_sql}",
                    (month, *scope_params)),
                'approved': scalar(
                    "SELECT COUNT(*) FROM activity_logs act JOIN approvals a ON a.id = act.approval_id "
                    "WHERE act.action_type = 'STATUS_CHANGE' AND act.new_value = 'Approved' "
                    f"AND substr(act.created_at, 1, 7) = ?{scope_sql}", (month, *scope_params)),
            })

    # My work: always the signed-in person's assigned queue, inside their locations.
    my_scope, my_params = scope_sql, scope_params
    if not is_exec:
        from assignees import approvals_for_user_sql, ensure_assignee_schema
        ensure_assignee_schema(cursor.connection)
        my_scope = f' AND {approvals_for_user_sql("a")}{scope_sql}'
        my_params = [user_id, user_id, *scope_params]
    my_work = {
        'open': scalar(f"SELECT COUNT(*) FROM approvals a WHERE current_status IN ({_OPEN_IN}){my_scope}", my_params),
        'overdue': scalar(
            f"SELECT COUNT(*) FROM approvals a WHERE current_status IN ({_UNFILED_IN}) AND {deadline} < ?{my_scope}",
            (today, *my_params)),
        'due_7': scalar(
            f"SELECT COUNT(*) FROM approvals a WHERE current_status IN ({_UNFILED_IN}) "
            f"AND {deadline} >= ? AND {deadline} <= ?{my_scope}",
            (today, d7, *my_params)),
        'critical': scalar(
            f"SELECT COUNT(*) FROM approvals a WHERE current_status IN ({_OPEN_IN}) AND priority = 'Critical'{my_scope}",
            my_params),
        'my_pending_expedites': scalar(
            "SELECT COUNT(*) FROM expedite_requests WHERE status = 'Pending' AND requested_by_id = ?", (user_id,)),
        'role': role,
        'scoped': is_exec,
        'personal_trend': is_exec,
    }
    return {
        'extra_kpis': extra_kpis,
        'priority_distribution': priority_distribution,
        'deadline_buckets': deadline_buckets,
        'waiting_at_authority': waiting_at_authority,
        'workload': workload,
        'monthly_trend': trend,
        'my_work': my_work,
        'insights_scope': 'assigned_location' if is_exec else 'organisation',
    }


@app.route('/api/stats', methods=['GET'])
def get_dashboard_stats():
    """Returns aggregated KPI metrics, status distributions, and attention lists.

    Legal Executives receive Immediate Attention and Recent Activity scoped to approvals
    assigned to them in their locations. Project-wise clearance progress is omitted for them
    (and project creation stays Legal Manager only via ACCESS_RULES)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    curr_date = today_str()
    user_id, role = g.user['id'], g.user['role']
    is_exec = role == EXECUTIVE
    scope_sql, scope_params = _executive_dashboard_scope(cursor, user_id, role, alias='a')
    # Location scope for every role (the executive scope above also limits to their assignments).
    loc_a, loc_a_params = location_scope_approvals(conn, 'a')
    loc_p, loc_p_params = location_scope_projects(conn, 'p')
    # ?project_id= narrows the counts to one project (the Overview project picker), same rules.
    project_filter = request.args.get('project_id', type=int)
    if project_filter:
        loc_a, loc_a_params = f'{loc_a} AND a.project_id = ?', [*loc_a_params, project_filter]
        loc_p, loc_p_params = f'{loc_p} AND p.id = ?', [*loc_p_params, project_filter]

    # 1. Total counts
    total_projects = cursor.execute(f"SELECT COUNT(*) FROM projects p WHERE 1=1{loc_p}", loc_p_params).fetchone()[0]
    total_approvals = cursor.execute(f"SELECT COUNT(*) FROM approvals a WHERE 1=1{loc_a}", loc_a_params).fetchone()[0]
    approved_count = cursor.execute(f"SELECT COUNT(*) FROM approvals a WHERE current_status = 'Approved'{loc_a}", loc_a_params).fetchone()[0]
    rejected_count = cursor.execute(f"SELECT COUNT(*) FROM approvals a WHERE current_status = 'Rejected'{loc_a}", loc_a_params).fetchone()[0]
    expired_count = cursor.execute(f"SELECT COUNT(*) FROM approvals a WHERE current_status = 'Expired'{loc_a}", loc_a_params).fetchone()[0]

    pending_statuses = ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required')
    pending_count = cursor.execute(
        f"SELECT COUNT(*) FROM approvals a WHERE current_status IN ({','.join(['?']*len(pending_statuses))}){loc_a}",
        (*pending_statuses, *loc_a_params)).fetchone()[0]

    # Submission Delayed / Due Soon — same rules as /api/deadlines (unfiled vs official deadline).
    deadline_sql = sql_date('official_deadline')
    pre_sub = workflow.PRE_SUBMISSION_STATUSES
    pre_ph = ','.join('?' * len(pre_sub))
    overdue_count = cursor.execute(f"""
        SELECT COUNT(*) FROM approvals a
        WHERE current_status IN ({pre_ph})
          AND {deadline_sql} IS NOT NULL
          AND {deadline_sql} < ?
{loc_a}
    """, (*pre_sub, curr_date, *loc_a_params)).fetchone()[0]

    date_30d = (datetime.strptime(curr_date, "%Y-%m-%d") + timedelta(days=30)).strftime("%Y-%m-%d")
    upcoming_deadlines_count = cursor.execute(f"""
        SELECT COUNT(*) FROM approvals a
        WHERE current_status IN ({pre_ph})
          AND {deadline_sql} IS NOT NULL
          AND {deadline_sql} >= ?
          AND {deadline_sql} <= ?
{loc_a}
    """, (*pre_sub, curr_date, date_30d, *loc_a_params)).fetchone()[0]

    # Renewal Tracker — same rule as the Deadlines card (workflow.renewal_watch).
    curr_day = datetime.strptime(curr_date, "%Y-%m-%d").date()
    renewal_filed = workflow.renewal_filed_ids(conn)
    renewal_rows = cursor.execute(
        f"SELECT * FROM approvals a WHERE current_status IN ('Approved', 'Expired'){loc_a}", loc_a_params).fetchall()
    renewals_due_count = 0
    renewal_overdue_count = 0
    renewal_due_soon_count = 0
    renewal_upcoming_count = 0
    expired_cert_count = 0
    for r in renewal_rows:
        watch = workflow.renewal_watch(r, curr_day, r['id'] in renewal_filed)
        if not watch:
            continue
        renewals_due_count += 1
        bucket = workflow.categorize_renewal_watch(watch)
        if bucket == 'overdue':
            renewal_overdue_count += 1
        elif bucket == 'due_soon':
            renewal_due_soon_count += 1
        elif bucket == 'upcoming':
            renewal_upcoming_count += 1
        elif bucket == 'expired':
            expired_cert_count += 1

    # 2. Status distribution
    all_statuses = [
        'Draft', 'Documents Pending', 'Ready for Submission', 'Submitted',
        'Under Review', 'Clarification Required', 'Approved', 'Rejected', 'Expired'
    ]
    status_counts = {}
    for st in all_statuses:
        cnt = cursor.execute(f"SELECT COUNT(*) FROM approvals a WHERE current_status = ?{loc_a}",
                             (st, *loc_a_params)).fetchone()[0]
        status_counts[st] = cnt

    # 3. Project-wise approval statistics — managers / admins only (executives never receive this).
    project_stats = []
    if not is_exec:
        projects_stats_rows = cursor.execute(f"""
            SELECT 
                p.id, p.code, p.name, p.status as project_status, p.project_manager,
                COUNT(a.id) as total_approvals,
                SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved_count,
                SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending_count,
                SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected_count,
                SUM(CASE WHEN a.current_status = 'Expired' THEN 1 ELSE 0 END) as expired_count,
                SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission')
                          AND {sql_date('a.official_deadline')} IS NOT NULL
                          AND {sql_date('a.official_deadline')} < ?
                     THEN 1 ELSE 0 END) as overdue_count
            FROM projects p
            LEFT JOIN approvals a ON p.id = a.project_id
            WHERE 1=1{loc_p}
            GROUP BY p.id
            ORDER BY p.id ASC
        """, (curr_date, *loc_p_params)).fetchall()
        for r in projects_stats_rows:
            d = dict(r)
            tot = d['total_approvals'] or 0
            appr = d['approved_count'] or 0
            d['completion_rate'] = round((appr / tot * 100), 1) if tot > 0 else 0
            project_stats.append(d)

    # 4. Authority-wise approval statistics (canonical seven only)
    from catalog import CANONICAL_AUTHORITY_CODES
    auth_placeholders = ','.join('?' * len(CANONICAL_AUTHORITY_CODES))
    auth_stats_rows = cursor.execute(f"""
        SELECT 
            auth.id, auth.code, auth.short_name, auth.name,
            COUNT(a.id) as total_approvals,
            SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved_count,
            SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending_count,
            SUM(CASE WHEN a.current_status = 'Clarification Required' THEN 1 ELSE 0 END) as clarification_count,
            SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission')
                      AND {sql_date('a.official_deadline')} IS NOT NULL
                      AND {sql_date('a.official_deadline')} < ?
                 THEN 1 ELSE 0 END) as overdue_count
        FROM authorities auth
        LEFT JOIN approvals a ON auth.id = a.authority_id{loc_a}
        WHERE auth.code IN ({auth_placeholders})
        GROUP BY auth.id
        ORDER BY total_approvals DESC
    """, (curr_date, *loc_a_params, *CANONICAL_AUTHORITY_CODES)).fetchall()
    authority_stats = rows_to_list(auth_stats_rows)

    # 5. Approvals requiring immediate attention (executives: assigned + location only)
    attention_deadline = sql_date('a.official_deadline')
    date_7d = (datetime.strptime(curr_date, "%Y-%m-%d") + timedelta(days=7)).strftime("%Y-%m-%d")
    immediate_attention_rows = cursor.execute(f"""
        SELECT 
            a.*, p.name as project_name, p.code as project_code,
            auth.code as authority_code, CASE WHEN auth.code = 'CUSTOM' THEN COALESCE(NULLIF(a.authority_name, ''), auth.short_name) ELSE auth.short_name END as authority_short_name
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE (
            a.current_status = 'Clarification Required'
            OR ({attention_deadline} IS NOT NULL AND {attention_deadline} < ? AND a.current_status IN ({_UNFILED_IN}))
            OR ({attention_deadline} IS NOT NULL AND {attention_deadline} >= ? AND {attention_deadline} <= ? AND a.current_status IN ({_UNFILED_IN}))
            OR (a.current_status = 'Expired')
        ){scope_sql}
        ORDER BY 
            CASE 
                WHEN {attention_deadline} < ? AND a.current_status IN ({_UNFILED_IN}) THEN 1
                WHEN a.current_status = 'Clarification Required' THEN 2
                WHEN a.current_status = 'Expired' THEN 3
                ELSE 4
            END,
            {attention_deadline} ASC
        LIMIT 10
    """, (curr_date, curr_date, date_7d, *scope_params, curr_date)).fetchall()
    
    curr_dt = datetime.strptime(curr_date, "%Y-%m-%d")
    immediate_attention = []
    for r in immediate_attention_rows:
        item = dict(r)
        # Compute urgency label; a missing or malformed deadline is simply "no deadline"
        deadline_dt = parse_iso_date(item.get('official_deadline'))
        active = item['current_status'] in workflow.PRE_SUBMISSION_STATUSES
        if deadline_dt and deadline_dt < curr_dt and active:
            days_over = (curr_dt - deadline_dt).days
            item['attention_reason'] = f'Overdue by {workflow.days_label(days_over)}'
            item['urgency_badge'] = 'danger'
        elif item['current_status'] == 'Clarification Required':
            item['attention_reason'] = 'Authority clarification notice pending'
            item['urgency_badge'] = 'warning'
        elif item['current_status'] == 'Expired':
            item['attention_reason'] = 'Statutory validity expired — renewal needed'
            item['urgency_badge'] = 'secondary'
        elif deadline_dt:
            days_left = (deadline_dt - curr_dt).days
            item['attention_reason'] = f'Official deadline in {workflow.days_label(days_left)}'
            item['urgency_badge'] = 'urgent'
        else:
            item['attention_reason'] = 'Needs attention'
            item['urgency_badge'] = 'secondary'
        immediate_attention.append(item)

    # 6. Recent approval activity (executives: only logs tied to their assigned, in-location approvals)
    if is_exec:
        recent_activities = cursor.execute(f"""
            SELECT act.*, p.name as project_name, a.approval_code, a.approval_type
            FROM activity_logs act
            JOIN approvals a ON act.approval_id = a.id
            JOIN projects p ON a.project_id = p.id
            WHERE 1=1{scope_sql}
            ORDER BY act.created_at DESC
            LIMIT 10
        """, scope_params).fetchall()
    else:
        recent_activities = cursor.execute(f"""
            SELECT act.*, p.name as project_name, a.approval_code, a.approval_type
            FROM activity_logs act
            JOIN projects p ON act.project_id = p.id
            LEFT JOIN approvals a ON act.approval_id = a.id
            WHERE 1=1{loc_p}
            ORDER BY act.created_at DESC
            LIMIT 10
        """, loc_p_params).fetchall()

    insights = dashboard_insights(cursor, curr_date, user_id, role)
    extra_kpis = insights.pop('extra_kpis')
    conn.close()

    return jsonify({
        **insights,
        'kpis': {
            'total_projects': total_projects,
            'total_approvals': total_approvals,
            'pending_approvals': pending_count,
            'approved_approvals': approved_count,
            'rejected_approvals': rejected_count,
            'overdue_approvals': overdue_count,
            'upcoming_deadlines': upcoming_deadlines_count,
            'renewals_due': renewals_due_count,
            'renewal_overdue': renewal_overdue_count,
            'renewal_due_soon': renewal_due_soon_count,
            'renewal_upcoming': renewal_upcoming_count,
            'expired_certificates': expired_cert_count,
            **extra_kpis
        },
        'status_distribution': status_counts,
        'project_stats': project_stats,
        'authority_stats': authority_stats,
        'immediate_attention': immediate_attention,
        'recent_activities': rows_to_list(recent_activities),
        'as_of_date': curr_date,
        'can_view_project_progress': not is_exec,
    })

# ============================================================================
# 2. PROJECT MANAGEMENT APIS
# ============================================================================

PROJECT_STATUSES = ('Planning', 'Statutory Clearance', 'Under Construction', 'Finishing Stage', 'Handover')
# What each stage means (shown beside the stage choice and on the Projects page).
PROJECT_STAGE_MEANINGS = {
    'Planning': 'Concept, land, design and approval strategy are being prepared. Statutory applications are not yet under way.',
    'Statutory Clearance': 'The sanctions needed to start building (layout, building permit, RERA registration, fire, environmental, aviation and similar NOCs) are being applied for or are awaiting decisions.',
    'Under Construction': 'Building work is under way. Ongoing approvals, renewals and compliance filings continue alongside.',
    'Finishing Stage': 'The structure is complete and finishing work is in progress. Completion-stage approvals (final fire NOC, utility connections, occupancy certificate) are being obtained.',
    'Handover': 'Completion approvals are in hand and units are being handed over to buyers. Post-completion compliance and renewals remain.',
}
# The project fields an edit may change (the code is fixed once registered), with their labels.
PROJECT_EDITABLE_FIELDS = {
    'name': 'Project name', 'location': 'Project location', 'project_manager': 'Project manager',
    'status': 'Project stage', 'project_type': 'Project type', 'rera_number': 'RERA registration number',
    'total_builtup_area': 'Built-up area', 'start_date': 'Start date', 'estimated_completion': 'Estimated completion',
    'description': 'Description',
}
_PROJECT_CODE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._/ \-]{1,39}$')

def project_error(message, field_errors, status):
    """Error body for project creation. `field_errors` maps form field -> message so the form can
    mark each offending field; `error` is the one-line summary."""
    return jsonify({'error': message, 'code': 'validation_error' if status == 400 else 'project_error',
                    'field_errors': field_errors}), status

def validate_new_project(data):
    """Validate and normalise a new project's fields. Returns (clean_values, {field: message});
    clean_values is only meaningful when there are no errors."""
    errors = {}
    clean = {}

    def text(field, label, required, max_len, default=''):
        raw = data.get(field)
        if raw is None:
            value = ''
        elif isinstance(raw, str):
            value = raw.strip()
        else:
            errors[field] = f"{label} must be text."
            return
        if not value:
            if required:
                errors[field] = f"{label} is required."
            else:
                clean[field] = default
            return
        if len(value) > max_len:
            errors[field] = f"{label} must be {max_len} characters or fewer."
            return
        clean[field] = value

    text('code', 'Project code', True, 40)
    text('name', 'Project name', True, 150)
    text('location', 'Project location', True, 200)
    text('project_manager', 'Project manager', True, 100)
    text('rera_number', 'RERA registration number', False, 50)
    text('project_type', 'Project type', False, 80, default='Residential High-Rise')
    text('total_builtup_area', 'Built-up area', False, 60)
    text('description', 'Description', False, 2000)

    if 'code' in clean and not _PROJECT_CODE_RE.match(clean['code']):
        errors['code'] = ("Project code must be 2-40 characters: letters, numbers, spaces and . _ / - only, "
                          "starting with a letter or number.")

    status = data.get('status')
    if not isinstance(status, str) or not status.strip():
        errors['status'] = 'Project stage is required.'
    elif status.strip() not in PROJECT_STATUSES:
        errors['status'] = f"Project stage must be one of: {', '.join(PROJECT_STATUSES)}."
    else:
        clean['status'] = status.strip()

    start = data.get('start_date')
    start_dt = parse_iso_date(start) if isinstance(start, str) else None
    if start in (None, '') or (isinstance(start, str) and not start.strip()):
        errors['start_date'] = 'Start date is required.'
    elif start_dt is None:
        errors['start_date'] = 'Start date is not a valid date. Use the format YYYY-MM-DD.'
    else:
        clean['start_date'] = start_dt.strftime('%Y-%m-%d')

    end = data.get('estimated_completion')
    if end is None or (isinstance(end, str) and end.strip() == ''):
        clean['estimated_completion'] = None
    else:
        end_dt = parse_iso_date(end) if isinstance(end, str) else None
        if end_dt is None:
            errors['estimated_completion'] = 'Estimated completion is not a valid date. Use the format YYYY-MM-DD.'
        elif start_dt and end_dt < start_dt:
            errors['estimated_completion'] = 'Estimated completion cannot be before the start date.'
        else:
            clean['estimated_completion'] = end_dt.strftime('%Y-%m-%d')

    return clean, errors


@app.route('/api/projects', methods=['GET', 'POST'])
def manage_projects():
    conn = get_db_connection()
    cursor = conn.cursor()
    curr_date = today_str()

    if request.method == 'GET':
        from locations import ensure_location_schema
        ensure_location_schema(conn)
        conn.commit()
        search = request.args.get('search', '').strip()
        status_filter = request.args.get('status', '').strip()

        query = f"""
            SELECT 
                p.*,
                l.city_group AS city_group,
                COUNT(a.id) as total_approvals,
                SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved_count,
                SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending_count,
                SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected_count,
                SUM(CASE WHEN a.current_status = 'Expired' THEN 1 ELSE 0 END) as expired_count,
                SUM(CASE WHEN {_DEADLINE_A} < ? AND a.current_status IN ({_UNFILED_IN}) THEN 1 ELSE 0 END) as overdue_count
            FROM projects p
            LEFT JOIN locations l ON l.id = p.location_id
            LEFT JOIN approvals a ON p.id = a.project_id
            WHERE 1=1
        """
        params = [curr_date]
        loc_sql, loc_params = location_scope_projects(conn, 'p')
        query += loc_sql
        params.extend(loc_params)

        if search:
            query += " AND (p.name LIKE ? OR p.code LIKE ? OR p.location LIKE ? OR p.project_manager LIKE ? OR p.rera_number LIKE ?)"
            s = f"%{search}%"
            params.extend([s, s, s, s, s])

        if status_filter:
            query += " AND p.status = ?"
            params.append(status_filter)

        query += " GROUP BY p.id ORDER BY p.id ASC"

        from project_covers import (
            ensure_project_cover_schema,
            public_cover_fields,
            seed_project_covers,
        )
        ensure_project_cover_schema(conn)
        # One-shot seed of curated covers for known My Home demo projects (idempotent).
        if not getattr(app, '_project_covers_seeded', False):
            app._project_covers_seeded = True
            try:
                seed_project_covers(conn)
            except Exception:
                app.logger.exception('Project cover seed skipped')

        rows = cursor.execute(query, params).fetchall()
        projects = []
        for r in rows:
            d = dict(r)
            tot = d['total_approvals'] or 0
            appr = d['approved_count'] or 0
            d['completion_rate'] = round((appr / tot * 100), 1) if tot > 0 else 0
            d.pop('cover_image', None)
            d.update(public_cover_fields(dict(r)))
            projects.append(d)

        conn.close()
        return jsonify(projects)

    elif request.method == 'POST':
        try:
            data = request.get_json(silent=True)
            if not isinstance(data, dict):
                return project_error('The request must be a JSON object.', {}, 400)

            clean, errors = validate_new_project(data)
            if errors:
                return project_error('Please correct the highlighted fields.', errors, 400)

            # Duplicates are compared ignoring case and surrounding spaces.
            dup = {}
            row = cursor.execute("SELECT name FROM projects WHERE LOWER(TRIM(code)) = LOWER(?)", (clean['code'],)).fetchone()
            if row:
                dup['code'] = f"Project code '{clean['code']}' is already used by '{row['name']}'. Codes must be unique."
            row = cursor.execute(
                "SELECT code FROM projects WHERE LOWER(TRIM(name)) = LOWER(?) AND LOWER(TRIM(location)) = LOWER(?)",
                (clean['name'], clean['location'])).fetchone()
            if row:
                dup['name'] = f"A project named '{clean['name']}' in {clean['location']} already exists (code {row['code']})."
            if clean['rera_number']:
                row = cursor.execute("SELECT code, name FROM projects WHERE LOWER(TRIM(rera_number)) = LOWER(?)",
                                     (clean['rera_number'],)).fetchone()
                if row:
                    dup['rera_number'] = f"RERA number '{clean['rera_number']}' is already registered to {row['code']} ({row['name']})."
            if dup:
                return project_error(next(iter(dup.values())), dup, 409)

            # Project and audit entry are written together or not at all. The acting user always
            # comes from the session, never the request body.
            cursor.execute("""
                INSERT INTO projects (code, name, location, project_manager, start_date, estimated_completion,
                                      status, rera_number, project_type, total_builtup_area, description)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (clean['code'], clean['name'], clean['location'], clean['project_manager'],
                  clean['start_date'], clean['estimated_completion'], clean['status'], clean['rera_number'],
                  clean['project_type'], clean['total_builtup_area'], clean['description']))
            new_id = cursor.lastrowid
            from locations import ensure_location_schema, set_project_location
            ensure_location_schema(conn)
            set_project_location(conn, new_id, clean['location'], _project_city_choice(conn, data))
            if not _project_in_own_scope(conn, new_id):
                conn.rollback()
                return project_error('You can only register projects in a city you are assigned to.',
                                     {'location': 'This location is in a city you are not assigned to.'}, 403)
            cursor.execute("""
                INSERT INTO activity_logs (project_id, user_name, user_role, action_type, details, new_value)
                VALUES (?, ?, ?, 'RECORD_CREATED', ?, ?)
            """, (new_id, g.user['name'], g.user['role'],
                  f"New project '{clean['name']}' created with code {clean['code']}", clean['code']))
            conn.commit()

            created = dict(cursor.execute("SELECT * FROM projects WHERE id = ?", (new_id,)).fetchone())
            created.update({'total_approvals': 0, 'approved_count': 0, 'pending_count': 0, 'rejected_count': 0,
                            'expired_count': 0, 'overdue_count': 0, 'completion_rate': 0})
            return jsonify({'success': True, 'id': new_id, 'message': 'Project created successfully',
                            'project': created}), 201

        except sqlite3.IntegrityError:
            # Another request registered the same code between the duplicate check and the insert.
            conn.rollback()
            return project_error('That project code (or RERA number) is already in use. Choose another.',
                                 {'code': 'That project code (or RERA number) is already in use.'}, 409)
        except Exception:
            conn.rollback()
            app.logger.exception('Project creation failed')
            return project_error('The project could not be saved because of a server error. Nothing was created.', {}, 500)
        finally:
            conn.close()


@app.route('/api/projects/<int:project_id>', methods=['GET', 'PUT', 'DELETE'])
def project_details(project_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    project = cursor.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not project:
        conn.close()
        return jsonify({'error': 'Project not found'}), 404

    if request.method == 'GET':
        # Get all associated statutory approvals
        approvals = cursor.execute("""
            SELECT a.*, auth.code as authority_code, auth.name as authority_full_name,
                   CASE WHEN auth.code = 'CUSTOM' THEN COALESCE(NULLIF(a.authority_name, ''), auth.short_name) ELSE auth.short_name END as authority_short_name, auth.portal_name
            FROM approvals a
            JOIN authorities auth ON a.authority_id = auth.id
            WHERE a.project_id = ?
            ORDER BY a.id ASC
        """, (project_id,)).fetchall()

        # Get all associated documents
        documents = cursor.execute("""
            SELECT d.*, a.approval_type, a.approval_code
            FROM documents d
            LEFT JOIN approvals a ON d.approval_id = a.id
            WHERE d.project_id = ?
            ORDER BY d.upload_date DESC
        """, (project_id,)).fetchall()

        # Get project activity history
        activities = cursor.execute("""
            SELECT act.*, a.approval_code, a.approval_type
            FROM activity_logs act
            LEFT JOIN approvals a ON act.approval_id = a.id
            WHERE act.project_id = ?
            ORDER BY act.created_at DESC
        """, (project_id,)).fetchall()

        # Compute summary
        tot = len(approvals)
        appr = sum(1 for a in approvals if a['current_status'] == 'Approved')
        comp_rate = round((appr / tot * 100), 1) if tot > 0 else 0

        from project_covers import ensure_project_cover_schema, public_cover_fields
        ensure_project_cover_schema(conn)
        project_dict = dict(project)
        project_dict['total_approvals'] = tot
        project_dict['approved_count'] = appr
        project_dict['completion_rate'] = comp_rate
        project_dict['approvals'] = rows_to_list(approvals)
        project_dict['documents'] = rows_to_list(documents)
        project_dict['activities'] = rows_to_list(activities)
        cover_src = project_dict.pop('cover_image', None)
        project_dict.update(public_cover_fields({**dict(project), 'cover_image': cover_src}))

        conn.close()
        return jsonify(project_dict)

    elif request.method == 'PUT':
        # Legal Manager only (auth rules). Only the fields sent are changed; each is
        # validated with the same rules as registration, and every change is written to the
        # activity log (which feeds the audit history) in the same transaction as the update.
        try:
            data = request.get_json(silent=True)
            if not isinstance(data, dict):
                return project_error('The request must be a JSON object.', {}, 400)
            unknown = sorted(set(data) - set(PROJECT_EDITABLE_FIELDS) - {'code', 'city'})
            if unknown:
                return project_error(f"These fields cannot be changed: {', '.join(unknown)}.",
                                     {name: 'This field cannot be changed.' for name in unknown}, 400)

            current = dict(project)
            if 'code' in data and str(data.get('code') or '').strip() != (current['code'] or '').strip():
                return project_error('The project code cannot be changed.',
                                     {'code': 'The project code cannot be changed once the project is registered.'}, 400)

            # Validate the project as it would look after the change. Problems in fields that were
            # not sent (older records may not meet today's rules) never block an edit of other fields.
            merged = {key: current.get(key) for key in PROJECT_EDITABLE_FIELDS}
            merged['code'] = current['code']
            merged.update({key: data[key] for key in PROJECT_EDITABLE_FIELDS if key in data})
            clean, errors = validate_new_project(merged)
            errors = {field: message for field, message in errors.items() if field in data}
            if errors:
                return project_error('Please correct the highlighted fields.', errors, 400)

            changes = {}
            for field in PROJECT_EDITABLE_FIELDS:
                if field in data and field in clean and (clean[field] or None) != (current.get(field) or None):
                    changes[field] = clean[field]
            if not changes:
                return jsonify({'success': True, 'changed': [], 'message': 'No changes to save.', 'project': current})

            dup = {}
            new_name = changes.get('name', current['name'])
            new_location = changes.get('location', current['location'])
            if 'name' in changes or 'location' in changes:
                row = cursor.execute(
                    "SELECT code FROM projects WHERE id != ? AND LOWER(TRIM(name)) = LOWER(?) AND LOWER(TRIM(location)) = LOWER(?)",
                    (project_id, new_name, new_location)).fetchone()
                if row:
                    dup['name'] = f"A project named '{new_name}' in {new_location} already exists (code {row['code']})."
            if changes.get('rera_number'):
                row = cursor.execute(
                    "SELECT code, name FROM projects WHERE id != ? AND LOWER(TRIM(rera_number)) = LOWER(?)",
                    (project_id, changes['rera_number'])).fetchone()
                if row:
                    dup['rera_number'] = f"RERA number '{changes['rera_number']}' is already registered to {row['code']} ({row['name']})."
            if dup:
                return project_error(next(iter(dup.values())), dup, 409)

            assignments = ", ".join(f"{field} = ?" for field in changes)
            cursor.execute(f"UPDATE projects SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                           (*changes.values(), project_id))
            if 'location' in changes:
                from locations import ensure_location_schema, set_project_location
                ensure_location_schema(conn)
                set_project_location(conn, project_id, changes['location'], _project_city_choice(conn, data))
                if not _project_in_own_scope(conn, project_id):
                    conn.rollback()
                    return project_error('You can only move a project to a city you are assigned to.',
                                         {'location': 'This location is in a city you are not assigned to.'}, 403)

            user_name, user_role = g.user['name'], g.user['role']
            if 'status' in changes:
                cursor.execute("""
                    INSERT INTO activity_logs (project_id, user_name, user_role, action_type, details, old_value, new_value)
                    VALUES (?, ?, ?, 'PROJECT_STAGE_CHANGED', ?, ?, ?)
                """, (project_id, user_name, user_role,
                      f"Project stage of '{new_name}' changed from '{current['status']}' to '{changes['status']}'.",
                      current['status'], changes['status']))
            others = [field for field in changes if field != 'status']
            if others:
                def shown(value):
                    text_value = '' if value is None else str(value)
                    text_value = text_value if len(text_value) <= 60 else text_value[:57] + '...'
                    return text_value or 'not set'
                detail = '; '.join(f"{PROJECT_EDITABLE_FIELDS[field]}: {shown(current.get(field))} -> {shown(changes[field])}"
                                   for field in others)
                cursor.execute("""
                    INSERT INTO activity_logs (project_id, user_name, user_role, action_type, details)
                    VALUES (?, ?, ?, 'RECORD_UPDATED', ?)
                """, (project_id, user_name, user_role, f"Project '{new_name}' updated. {detail}."))
            conn.commit()
            updated = dict(cursor.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone())
            return jsonify({'success': True, 'changed': list(changes), 'message': 'Project updated successfully',
                            'project': updated})
        except sqlite3.IntegrityError:
            conn.rollback()
            return project_error('That RERA number is already in use by another project.',
                                 {'rera_number': 'That RERA number is already in use.'}, 409)
        except Exception:
            conn.rollback()
            app.logger.exception('Project update failed')
            return project_error('The project could not be updated because of a server error. Nothing was changed.', {}, 500)
        finally:
            conn.close()

    elif request.method == 'DELETE':
        approvals_count = cursor.execute("SELECT COUNT(*) FROM approvals WHERE project_id = ?", (project_id,)).fetchone()[0]
        documents_count = cursor.execute("SELECT COUNT(*) FROM documents WHERE project_id = ?", (project_id,)).fetchone()[0]
        audit.record(conn, 'PROJECT_DELETED',
                     f"Deleted project {project['code']} - {project['name']} together with {approvals_count} approval(s) "
                     f"and {documents_count} document record(s).",
                     'PROJECT', entity_type='project', entity_id=project_id, entity_label=project['name'],
                     project_id=project_id, project_name=project['name'], old_value=project['status'], new_value='Deleted')
        cursor.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Project deleted successfully'})


@app.route('/api/projects/<int:project_id>/cover', methods=['GET', 'POST', 'DELETE'])
def project_cover(project_id):
    """Serve, upload, or clear a project directory cover image."""
    from project_covers import cover_stored_path, ensure_project_cover_schema, public_cover_fields
    from werkzeug.utils import secure_filename

    conn = get_db_connection()
    try:
        ensure_project_cover_schema(conn)
        project = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not project:
            return jsonify({'error': 'Project not found'}), 404
        project = dict(project)

        if request.method == 'GET':
            path = cover_stored_path(project.get('cover_image'))
            if path is None:
                return jsonify({'error': 'No cover image for this project.'}), 404
            ext = file_extension(path)
            mime = _DOWNLOAD_TYPES.get(ext, 'application/octet-stream')
            return send_file(path, mimetype=mime, conditional=True)

        if request.method == 'DELETE':
            stored = project.get('cover_image')
            path = cover_stored_path(stored)
            conn.execute(
                "UPDATE projects SET cover_image = NULL, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (project_id,),
            )
            conn.commit()
            if path and os.path.isfile(path):
                try:
                    os.remove(path)
                except OSError:
                    pass
            return jsonify({'success': True, 'cover_available': False, 'cover_url': None})

        # POST — upload JPEG/PNG cover
        upload = request.files.get('file') or request.files.get('cover')
        if upload is None or not upload.filename:
            return jsonify({'error': 'Choose an image file (JPEG or PNG).'}), 400
        head = upload.stream.read(1024)
        upload.stream.seek(0)
        kind = sniff_format(head)
        if kind not in ('jpeg', 'png'):
            return jsonify({'error': 'Cover must be a JPEG or PNG image.'}), 400
        ext = 'jpg' if kind == 'jpeg' else 'png'
        original = secure_filename(upload.filename) or f'cover.{ext}'
        stem = original.rsplit('.', 1)[0][:40] or 'cover'
        code = re.sub(r'[^A-Za-z0-9._-]+', '_', (project.get('code') or f'p{project_id}').lower())
        stored = f'project-cover-{project_id}_{code}_{stem}.{ext}'
        dest = os.path.join(app.config['UPLOAD_FOLDER'], stored)
        if os.path.exists(dest):
            stored = f'project-cover-{project_id}_{code}_{os.urandom(4).hex()}.{ext}'
            dest = os.path.join(app.config['UPLOAD_FOLDER'], stored)
        upload.save(dest)

        old = cover_stored_path(project.get('cover_image'))
        conn.execute(
            "UPDATE projects SET cover_image = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (stored, project_id),
        )
        conn.commit()
        if old and os.path.normcase(old) != os.path.normcase(dest) and os.path.isfile(old):
            try:
                os.remove(old)
            except OSError:
                pass

        fields = public_cover_fields({'id': project_id, 'cover_image': stored})
        return jsonify({'success': True, **fields})
    finally:
        conn.close()


# ============================================================================
# 3. STATUTORY APPROVAL MANAGEMENT APIS
# ============================================================================

@app.route('/api/approvals', methods=['GET', 'POST'])
def manage_approvals():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'GET':
        project_id = request.args.get('project_id')
        authority_id = request.args.get('authority_id')
        status = request.args.get('status')
        assigned_to_id = request.args.get('assigned_to_id')
        priority = request.args.get('priority')
        search = request.args.get('search', '').strip()
        ensure_checklist_schema(conn)

        query = """
            SELECT 
                a.*,
                p.name as project_name, p.code as project_code, p.location as project_location,
                p.location_id as project_location_id,
                l.city_group as city_group,
                (SELECT COUNT(*) FROM approval_checklist_items c WHERE c.approval_id = a.id) AS checklist_total,
                (SELECT COUNT(*) FROM approval_checklist_items c
                  WHERE c.approval_id = a.id AND c.status = 'Uploaded') AS checklist_uploaded,
                CASE WHEN auth.code = 'CUSTOM' THEN COALESCE(NULLIF(a.authority_name, ''), auth.short_name) ELSE auth.short_name END as authority_short_name, auth.code as authority_code, auth.portal_name
            FROM approvals a
            JOIN projects p ON a.project_id = p.id
            LEFT JOIN locations l ON l.id = p.location_id
            JOIN authorities auth ON a.authority_id = auth.id
            WHERE 1=1
        """
        params = []
        loc_sql, loc_params = location_scope_projects(conn, 'p')
        query += loc_sql
        params.extend(loc_params)

        if project_id:
            query += " AND a.project_id = ?"
            params.append(project_id)
        if authority_id:
            query += " AND a.authority_id = ?"
            params.append(authority_id)
        if status:
            query += " AND a.current_status = ?"
            params.append(status)
        if assigned_to_id:
            query += (" AND (a.assigned_to_id = ? OR EXISTS (SELECT 1 FROM approval_assignees aa "
                      "WHERE aa.approval_id = a.id AND aa.user_id = ?))")
            params.extend([assigned_to_id, assigned_to_id])
        if priority:
            query += " AND a.priority = ?"
            params.append(priority)
        custom = request.args.get('custom')
        if custom in ('1', 'true', 'yes'):
            query += " AND a.is_custom = 1"
        elif custom in ('0', 'false', 'no'):
            query += " AND COALESCE(a.is_custom, 0) = 0"

        if search:
            query += """ AND (
                a.approval_code LIKE ? OR 
                a.reference_number LIKE ? OR 
                a.approval_type LIKE ? OR 
                a.authority_name LIKE ? OR 
                p.name LIKE ? OR 
                a.assigned_to_name LIKE ? OR 
                a.remarks LIKE ?
            )"""
            s = f"%{search}%"
            params.extend([s, s, s, s, s, s, s])

        query += " ORDER BY a.id DESC"
        rows = cursor.execute(query, params).fetchall()
        from assignees import attach_assignees, ensure_assignee_schema
        ensure_assignee_schema(conn)
        out = []
        for row in rows_to_list(rows):
            out.append(attach_assignees(conn, row))
        conn.close()
        return jsonify(out)

    elif request.method == 'POST':
        data = request.json or {}
        from catalog import (
            CANONICAL_AUTHORITY_CODES, CUSTOM_APPROVAL_TYPE_MAX, CUSTOM_AUTHORITY_NAME_MAX,
            ensure_custom_authority,
        )
        is_custom = bool(data.get('is_custom'))
        if isinstance(data.get('approval_type'), str):
            data['approval_type'] = ' '.join(data['approval_type'].split())
        custom_authority_name = ' '.join(str(data.get('custom_authority_name') or '').split())
        required = ['project_id', 'approval_type']
        if not (is_custom and custom_authority_name):
            required.append('authority_id')
        for req in required:
            if not data.get(req):
                conn.close()
                if req == 'authority_id' and is_custom:
                    return jsonify({'error': 'Choose an issuing authority or type its name.'}), 400
                return jsonify({'error': f"Field '{req}' is required"}), 400
        if is_custom:
            if len(data['approval_type']) < 3:
                conn.close()
                return jsonify({'error': 'Enter a custom approval name of at least 3 characters.'}), 400
            if len(data['approval_type']) > CUSTOM_APPROVAL_TYPE_MAX:
                conn.close()
                return jsonify({'error': f'Keep the approval name under {CUSTOM_APPROVAL_TYPE_MAX} characters.'}), 400
            if len(custom_authority_name) > CUSTOM_AUTHORITY_NAME_MAX:
                conn.close()
                return jsonify({'error': f'Keep the authority name under {CUSTOM_AUTHORITY_NAME_MAX} characters.'}), 400

        # Optional dates: empty values become NULL, malformed ones are rejected.
        # expected_approval_date is no longer collected; ignore if a client still sends it.
        dates, date_error = clean_optional_dates(data, [
            'submission_date', 'official_deadline',
            'validity_expiry_date', 'renewal_due_date'
        ])
        if date_error:
            conn.close()
            return jsonify({'error': date_error}), 400
        dates['expected_approval_date'] = None

        # Catalog approvals pick one of the seven canonical authorities. A custom approval may
        # pick one of those too, or name any other issuing body (linked to the CUSTOM row).
        if is_custom and custom_authority_name:
            authority_id = ensure_custom_authority(conn)
            authority_name = custom_authority_name
        else:
            auth_row = cursor.execute(
                "SELECT id, code, name, short_name FROM authorities WHERE id = ?", (data['authority_id'],)
            ).fetchone()
            if not auth_row:
                conn.close()
                return jsonify({'error': 'Invalid authority_id'}), 400
            if auth_row['code'] not in CANONICAL_AUTHORITY_CODES:
                conn.close()
                return jsonify({
                    'error': 'That authority is no longer offered. Choose one of the seven statutory authorities.'
                }), 400
            authority_id = auth_row['id']
            authority_name = auth_row['short_name']

        # Assignees: executives always include themselves; managers/admins may send several ids.
        from assignees import set_assignees
        if g.user['role'] == EXECUTIVE:
            assignee_ids = [g.user['id']]
        else:
            raw_ids = data.get('assigned_to_ids')
            if raw_ids is None and data.get('assigned_to_id') is not None:
                raw_ids = [data.get('assigned_to_id')]
            assignee_ids = list(raw_ids or [])
        assigned_to_id = None
        assigned_to_name = None
        if assignee_ids:
            first = cursor.execute("SELECT id, name, role, active FROM users WHERE id = ?",
                                  (int(assignee_ids[0]),)).fetchone()
            problem = assignee_problem(first)
            if problem:
                conn.close()
                return jsonify({'error': problem}), 400
            assigned_to_id = first['id']
            assigned_to_name = first['name']

        # New records start in prep only. Submitted / Approved / etc. require documents,
        # manager sign-off and the normal transition gates after create.
        CREATE_ALLOWED_STATUSES = ('Draft', 'Documents Pending', 'Ready for Submission')
        current_status = data.get('current_status', 'Documents Pending')
        if current_status not in CREATE_ALLOWED_STATUSES:
            conn.close()
            return jsonify({
                'error': (
                    f"New approvals must start as one of {list(CREATE_ALLOWED_STATUSES)}. "
                    "Upload documents and complete manager sign-off before moving further."
                )
            }), 400
        # No priority (or 'Auto') lets the dates decide; a chosen level is a manual override.
        chosen_priority = data.get('priority') or workflow.AUTO_PRIORITY
        if chosen_priority != workflow.AUTO_PRIORITY and chosen_priority not in workflow.PRIORITIES:
            conn.close()
            return jsonify({'error': f"Invalid priority '{chosen_priority}'. Must be Auto or one of {list(workflow.PRIORITIES)}"}), 400
        priority_manual = 0 if chosen_priority == workflow.AUTO_PRIORITY else 1
        priority = workflow.NO_DATE_PRIORITY if not priority_manual else chosen_priority

        renewal_required = bool(data.get('renewal_required'))
        lead, lead_error = clean_lead_period(data, required_when_renewal=renewal_required)
        if lead_error:
            conn.close()
            return jsonify({'error': lead_error}), 400
        lead_period, lead_unit = lead if lead else (None, workflow.DEFAULT_LEAD_UNIT)
        if renewal_required and lead_period is None:
            lead_period, lead_unit = workflow.DEFAULT_LEAD_PERIOD, lead_unit or workflow.DEFAULT_LEAD_UNIT
        dates['renewal_due_date'] = resolve_renewal_due(dates, lead_period, lead_unit, renewal_required)

        # The approval code is derived from the row's own primary key (AUTOINCREMENT ids are
        # never reused, even after deletions), so a code is unique and always matches its ID.
        # The row is inserted with a unique placeholder and given its real code in the same
        # transaction; nothing is visible to other connections until the commit below.
        placeholder_code = f"PENDING-{uuid.uuid4().hex}"
        cursor.execute("""
            INSERT INTO approvals (
                approval_code, project_id, authority_id, approval_type, authority_name,
                reference_number, submission_date, current_status, assigned_to_id, assigned_to_name,
                assigned_by_name, expected_approval_date, official_deadline, validity_expiry_date,
                renewal_required, renewal_due_date, authority_lead_period, authority_lead_unit,
                priority, remarks, fee_amount, challan_number, is_custom
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            placeholder_code,
            data['project_id'],
            authority_id,
            data['approval_type'],
            authority_name,
            data.get('reference_number'),
            dates['submission_date'],
            current_status,
            assigned_to_id,
            assigned_to_name,
            g.user['name'],
            dates['expected_approval_date'],
            dates['official_deadline'],
            dates['validity_expiry_date'],
            1 if renewal_required else 0,
            dates['renewal_due_date'],
            lead_period,
            lead_unit or workflow.DEFAULT_LEAD_UNIT,
            priority,
            data.get('remarks', ''),
            float(data.get('fee_amount', 0.0) or 0.0),
            data.get('challan_number'),
            1 if is_custom else 0,
        ))
        new_id = cursor.lastrowid
        approval_code = f"LGL-2026-{new_id:03d}"
        cursor.execute("UPDATE approvals SET approval_code = ?, base_priority = ?, priority_manual = ? WHERE id = ?",
                       (approval_code, priority, priority_manual, new_id))

        # Activity log
        user_name = g.user['name']
        user_role = g.user['role']
        cursor.execute("""
            INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, new_value)
            VALUES (?, ?, ?, ?, 'RECORD_CREATED', ?, ?)
        """, (new_id, data['project_id'], user_name, user_role, f"Created new statutory approval request '{data['approval_type']}' ({approval_code})", current_status))
        # Automatic priority starts from the dates (a deadline already close or passed is Critical).
        workflow.recalculate_priority(conn, new_id, app_today(), log=False)

        # Notification if high priority or has assigned executive
        if assigned_to_name:
            cursor.execute("""
                INSERT INTO notifications (title, message, type, approval_id, project_id)
                VALUES (?, ?, ?, ?, ?)
            """, (
                f"NEW ASSIGNMENT: {approval_code}",
                f"{approval_code} - {data['approval_type']} assigned to {assigned_to_name}.",
                'INFO',
                new_id,
                data['project_id']
            ))

        try:
            primary, people = set_assignees(conn, new_id, assignee_ids, assigned_by_name=g.user['name'])
            if people:
                assigned_to_name = ', '.join(p['name'] for p in people)
        except ValueError as exc:
            conn.rollback()
            conn.close()
            return jsonify({'error': str(exc)}), 400

        conn.commit()
        conn.close()
        return jsonify({'success': True, 'id': new_id, 'approval_code': approval_code,
                        'assigned_to_name': assigned_to_name,
                        'message': 'Approval record created successfully'}), 201


@app.route('/api/approvals/<int:approval_id>', methods=['GET', 'PUT', 'DELETE'])
def approval_detail(approval_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    approval = cursor.execute("""
        SELECT 
            a.*,
            p.name as project_name, p.code as project_code, p.location as project_location, p.project_manager, p.rera_number as project_rera,
            auth.code as authority_code, auth.name as authority_full_name, CASE WHEN auth.code = 'CUSTOM' THEN COALESCE(NULLIF(a.authority_name, ''), auth.short_name) ELSE auth.short_name END as authority_short_name,
            auth.portal_name, auth.contact_email, auth.contact_phone
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE a.id = ?
    """, (approval_id,)).fetchone()

    if not approval:
        conn.close()
        return jsonify({'error': 'Approval record not found'}), 404

    if request.method == 'GET':
        # Get linked documents
        docs = cursor.execute("""
            SELECT * FROM documents WHERE approval_id = ? ORDER BY upload_date DESC
        """, (approval_id,)).fetchall()

        # Get activity logs
        activities = cursor.execute("""
            SELECT * FROM activity_logs WHERE approval_id = ? ORDER BY created_at DESC
        """, (approval_id,)).fetchall()

        # Get verified deadlines
        verified_deadlines = cursor.execute("""
            SELECT * FROM verified_deadlines WHERE approval_id = ? ORDER BY entered_date DESC
        """, (approval_id,)).fetchall()

        res = dict(approval)
        res['documents'] = [public_document(d) for d in docs]
        res['activities'] = rows_to_list(activities)
        res['verified_deadlines'] = rows_to_list(verified_deadlines)
        # Workflow data: every internal review decision, expedite requests, renewals and which of
        # the regulatory dates currently carry a verified citation.
        res['reviews'] = rows_to_list(cursor.execute(
            "SELECT * FROM approval_reviews WHERE approval_id = ? ORDER BY id DESC", (approval_id,)).fetchall())
        res['expedite_requests'] = expedite_requests_for(conn, approval_id)
        res['renewals'] = renewals_for(conn, approval_id)
        res['date_verification'] = workflow.verification_map(conn, [approval]).get(approval_id, {})
        res['priority_auto'] = bool(approval['priority_reason'])
        suggested, suggested_reason = workflow.date_priority(
            approval, app_today(), workflow._renewal_filed(conn, approval_id))
        res['priority_suggested'] = suggested
        res['priority_suggested_reason'] = suggested_reason
        lead_value, lead_unit = workflow.lead_period_of(approval)
        res['authority_lead_period'] = lead_value if lead_value is not None else res.get('authority_lead_period')
        res['authority_lead_unit'] = lead_unit
        res['recommended_renewal_due_date'] = workflow.recommended_renewal_due_date(
            approval['validity_expiry_date'], lead_value, lead_unit)
        res['preparation_should_begin'] = workflow.preparation_should_begin(approval, app_today())
        from assignees import attach_assignees, ensure_assignee_schema
        ensure_assignee_schema(conn)
        attach_assignees(conn, res)
        res['checklist'] = checklist_payload(conn, approval)

        conn.close()
        return jsonify(res)

    elif request.method == 'PUT':
        denied = deny_unless_assignee(approval)
        if denied:
            conn.close()
            return denied
        data = request.json or {}
        # Omitted or empty dates leave the stored value unchanged; malformed ones are rejected
        dates, date_error = clean_optional_dates(data, [
            'submission_date', 'expected_approval_date', 'official_deadline',
            'validity_expiry_date', 'renewal_due_date'
        ])
        if date_error:
            conn.close()
            return jsonify({'error': date_error}), 400
        # A level chosen here overrides the dates (priority_manual = 1); 'Auto' hands it back.
        new_priority = data.get('priority')
        manual_flag = None
        if new_priority is not None:
            was_manual = workflow.is_manual_priority(approval)
            if new_priority == workflow.AUTO_PRIORITY:
                manual_flag = 0 if was_manual else None
                new_priority = None
            elif new_priority not in workflow.PRIORITIES:
                conn.close()
                return jsonify({'error': f"Invalid priority '{new_priority}'. Must be Auto or one of {list(workflow.PRIORITIES)}"}), 400
            elif was_manual and new_priority == workflow.base_priority_of(approval):
                new_priority = None
            else:
                manual_flag = 1
            if manual_flag is not None:
                if approval['current_status'] in workflow.CLOSED_STATUSES:
                    conn.close()
                    return jsonify({'error': f"The priority of {workflow.indefinite_article(approval['current_status'])} {approval['current_status']} approval cannot be changed."}), 409
                if approval['expedited'] and new_priority != 'Critical':
                    conn.close()
                    return jsonify({'error': 'This case has been expedited and stays Critical until it is closed.'}), 409
        lead, lead_error = clean_lead_period(data)
        if lead_error:
            conn.close()
            return jsonify({'error': lead_error}), 400
        # Explicit blank renewal_due_date while tracking renewal → recommend from validity − lead.
        # Omitted renewal_due_date leaves the stored due unchanged (COALESCE below).
        renewal_flag = data.get('renewal_required')
        will_track = (
            True if renewal_flag is True or renewal_flag == 1
            else (False if renewal_flag is False or renewal_flag == 0 else bool(approval['renewal_required']))
        )
        if lead is not None:
            lead_period, lead_unit = lead
        else:
            lead_period, lead_unit = workflow.lead_period_of(approval)
        if 'renewal_due_date' in data and not dates['renewal_due_date']:
            dates['renewal_due_date'] = resolve_renewal_due(
                {
                    'validity_expiry_date': dates['validity_expiry_date'] or approval['validity_expiry_date'],
                    'renewal_due_date': None,
                },
                lead_period, lead_unit, will_track,
            )

        # Track what changed for audit log
        cursor.execute("""
            UPDATE approvals SET
                approval_type = COALESCE(?, approval_type),
                reference_number = COALESCE(?, reference_number),
                submission_date = COALESCE(?, submission_date),
                expected_approval_date = COALESCE(?, expected_approval_date),
                official_deadline = COALESCE(?, official_deadline),
                validity_expiry_date = COALESCE(?, validity_expiry_date),
                renewal_required = COALESCE(?, renewal_required),
                renewal_due_date = COALESCE(?, renewal_due_date),
                authority_lead_period = CASE WHEN ? THEN ? ELSE authority_lead_period END,
                authority_lead_unit = CASE WHEN ? THEN ? ELSE authority_lead_unit END,
                base_priority = COALESCE(?, base_priority),
                remarks = COALESCE(?, remarks),
                fee_amount = COALESCE(?, fee_amount),
                challan_number = COALESCE(?, challan_number),
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (
            data.get('approval_type'),
            data.get('reference_number'),
            dates['submission_date'],
            dates['expected_approval_date'],
            dates['official_deadline'],
            dates['validity_expiry_date'],
            1 if data.get('renewal_required') else (0 if data.get('renewal_required') is False else None),
            dates['renewal_due_date'],
            1 if lead is not None else 0,
            lead[0] if lead is not None else None,
            1 if lead is not None else 0,
            (lead[1] if lead is not None else None) or workflow.DEFAULT_LEAD_UNIT,
            new_priority,
            data.get('remarks'),
            data.get('fee_amount'),
            data.get('challan_number'),
            approval_id
        ))
        # Custom approvals that name their own issuing body may rename it.
        if approval['authority_code'] == 'CUSTOM' and 'custom_authority_name' in data:
            new_auth_name = ' '.join(str(data.get('custom_authority_name') or '').split())
            if new_auth_name:
                cursor.execute("UPDATE approvals SET authority_name = ? WHERE id = ?",
                               (new_auth_name[:150], approval_id))

        user_name = g.user['name']
        user_role = g.user['role']
        cursor.execute("""
            INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details)
            VALUES (?, ?, ?, ?, 'RECORD_UPDATED', ?)
        """, (approval_id, approval['project_id'], user_name, user_role, f"Updated approval details for {approval['approval_code']}."))
        # Every change to a tracked date is recorded with its old and new value.
        workflow.log_date_changes(
            conn, approval, {f: dates[f] or approval[f] for f in dates}, user_name, user_role, 'the approval edit form')
        today = app_today()
        if manual_flag is not None:
            # A person set the priority (or handed it back to the dates): record it as their change.
            cursor.execute("UPDATE approvals SET priority_manual = ? WHERE id = ?", (manual_flag, approval_id))
            outcome = workflow.recalculate_priority(conn, approval_id, today, log=False)
            how = 'set manually' if manual_flag else 'handed back to the dates'
            cursor.execute("""
                INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value)
                VALUES (?, ?, ?, ?, 'PRIORITY_CHANGED', ?, ?, ?)
            """, (approval_id, approval['project_id'], user_name, user_role,
                  f"Priority {how}: {approval['priority']} → {outcome['new']} (approval edit form).",
                  approval['priority'], outcome['new']))
        else:
            workflow.recalculate_priority(conn, approval_id, today)   # dates may have moved

        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Approval record updated successfully'})

    elif request.method == 'DELETE':
        # Deleting an approval also removes its own timeline, so the audit history keeps a record
        # of what was deleted, by whom, and what it contained.
        body = request.get_json(silent=True) or {}
        reason = ' '.join(str(body.get('reason') or '').split())[:500] if isinstance(body, dict) else ''
        counts = {name: cursor.execute(f"SELECT COUNT(*) FROM {table} WHERE approval_id = ?", (approval_id,)).fetchone()[0]
                  for name, table in (('documents', 'documents'), ('renewals', 'renewals'), ('timeline entries', 'activity_logs'))}
        audit.record(conn, 'APPROVAL_DELETED',
                     f"Deleted approval {approval['approval_code']} ({approval['approval_type']}, {approval['authority_short_name']}) "
                     f"of project {approval['project_name']}; status was {approval['current_status']}, assigned to "
                     f"{approval['assigned_to_name'] or 'nobody'}. It had {counts['documents']} document record(s), "
                     f"{counts['renewals']} renewal(s) and {counts['timeline entries']} timeline entries. "
                     f"Reason: {reason or 'not given'}.",
                     'APPROVAL', approval=approval, old_value=approval['current_status'], new_value='Deleted')
        cursor.execute("DELETE FROM approvals WHERE id = ?", (approval_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Approval record deleted successfully'})


# ============================================================================
# 4. WORKFLOW & STATUS TRANSITIONS (ServiceNow Style)
# ============================================================================

@app.route('/api/approvals/<int:approval_id>/status', methods=['PATCH'])
def update_approval_status(approval_id):
    """
    Handles workflow status transitions.
    Accepts: new_status, remarks, user_name, user_role, official_deadline, reference_number, validity_expiry_date
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    approval = cursor.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if not approval:
        conn.close()
        return jsonify({'error': 'Approval not found'}), 404

    denied = deny_unless_assignee(approval)
    if denied:
        conn.close()
        return denied

    data = request.json or {}
    new_status = data.get('new_status')
    valid_statuses = list(workflow.STATUSES)
    if new_status not in valid_statuses:
        conn.close()
        return jsonify({'error': f"Invalid status '{new_status}'. Must be one of {valid_statuses}"}), 400

    old_status = approval['current_status']
    user_name = g.user['name']
    user_role = g.user['role']
    progress_remarks = (data.get('remarks') or '').strip() if isinstance(data.get('remarks') or '', str) else ''

    # Append to existing remarks with timestamp
    updated_remarks = approval['remarks'] or ''
    timestamp_note = f"\n[{today_str()} - {user_name} ({user_role})]: Status changed from {old_status} to {new_status}."
    if progress_remarks:
        timestamp_note += f" Remarks: {progress_remarks}"
    new_remarks = (updated_remarks + timestamp_note).strip()

    # Optional fields updated along with status. Empty dates keep the stored value;
    # malformed dates are rejected before anything is written.
    dates, date_error = clean_optional_dates(
        data, ['submission_date', 'official_deadline', 'validity_expiry_date', 'certificate_issue_date'])
    if date_error:
        conn.close()
        return jsonify({'error': date_error}), 400
    supplied_reference = data.get('reference_number').strip() if isinstance(data.get('reference_number'), str) else ''
    reference_number = supplied_reference or approval['reference_number']
    submission_date = dates['submission_date'] or approval['submission_date']
    official_deadline = dates['official_deadline'] or approval['official_deadline']
    validity_expiry_date = dates['validity_expiry_date'] or approval['validity_expiry_date']
    certificate_issue_date = dates.get('certificate_issue_date') or (
        approval['certificate_issue_date'] if 'certificate_issue_date' in approval.keys() else None)

    lead_for_check = data.get('authority_lead_period')
    if lead_for_check in (None, '') and 'authority_lead_period' in approval.keys():
        lead_for_check = approval['authority_lead_period']

    # The workflow rules: allowed moves only, and the documents / review / reference / remarks
    # each move needs. Nothing has been written yet when a rule refuses the change.
    today = app_today()
    if new_status == 'Submitted' and not submission_date:
        submission_date = today.isoformat()      # filed today unless a date is given
    violation = workflow.check_transition(
        conn, approval, new_status, user_role,
        {'remarks': progress_remarks, 'reference_number': supplied_reference,
         'validity_expiry_date': dates['validity_expiry_date'],
         'certificate_issue_date': dates.get('certificate_issue_date'),
         'authority_lead_period': lead_for_check},
        today)
    if violation:
        conn.close()
        return jsonify({'error': violation[1]}), violation[0]

    if new_status == 'Approved':
        # Renewal tracking starts when the certificate is granted.
        lead, lead_error = clean_lead_period(data, required_when_renewal=True)
        if lead_error:
            conn.close()
            return jsonify({'error': lead_error}), 400
        lead_period, lead_unit = lead if lead else (
            approval['authority_lead_period'],
            (approval['authority_lead_unit'] if 'authority_lead_unit' in approval.keys() else None) or workflow.DEFAULT_LEAD_UNIT,
        )
        renewal_due_date = resolve_renewal_due(
            {'validity_expiry_date': validity_expiry_date, 'renewal_due_date': data.get('renewal_due_date')},
            lead_period, lead_unit, True)
        cursor.execute("""
            UPDATE approvals SET
                current_status = ?,
                remarks = ?,
                reference_number = ?,
                submission_date = ?,
                official_deadline = ?,
                validity_expiry_date = ?,
                certificate_issue_date = ?,
                renewal_required = 1,
                renewal_due_date = ?,
                authority_lead_period = ?,
                authority_lead_unit = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (
            new_status, new_remarks, reference_number, submission_date, official_deadline,
            validity_expiry_date, certificate_issue_date, renewal_due_date,
            lead_period, lead_unit or workflow.DEFAULT_LEAD_UNIT, approval_id,
        ))
    else:
        cursor.execute("""
            UPDATE approvals SET
                current_status = ?,
                remarks = ?,
                reference_number = ?,
                submission_date = ?,
                official_deadline = ?,
                validity_expiry_date = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (new_status, new_remarks, reference_number, submission_date, official_deadline, validity_expiry_date, approval_id))

    # Audit trail
    cursor.execute("""
        INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value)
        VALUES (?, ?, ?, ?, 'STATUS_CHANGE', ?, ?, ?)
    """, (
        approval_id,
        approval['project_id'],
        user_name,
        user_role,
        f"Workflow status changed from '{old_status}' to '{new_status}'. {progress_remarks}",
        old_status,
        new_status
    ))
    workflow.log_date_changes(
        conn, approval,
        {'submission_date': submission_date, 'official_deadline': official_deadline,
         'validity_expiry_date': validity_expiry_date},
        user_name, user_role, 'the workflow status form')
    if new_status in workflow.CLOSED_STATUSES:
        workflow.cancel_pending_expedites(conn, approval, f"The approval is now {new_status}.")
        # A closed approval stops carrying the Expedited flag and its Critical priority; the expedite
        # requests and their history stay.
        workflow.end_expedite(conn, approval_id, today, new_status)
    # Dates or status moved, so the date-driven priority may change with them.
    workflow.recalculate_priority(conn, approval_id, today)

    # Trigger notifications based on status
    if new_status == 'Clarification Required':
        cursor.execute("""
            INSERT INTO notifications (title, message, type, approval_id, project_id)
            VALUES (?, ?, 'URGENT', ?, ?)
        """, (
            f"CLARIFICATION REQUIRED: {approval['approval_code']}",
            f"{approval['approval_code']} ({approval['approval_type']}) requires query response: {progress_remarks or 'Authority raised query'}",
            approval_id,
            approval['project_id']
        ))
    elif new_status == 'Approved':
        cursor.execute("""
            INSERT INTO notifications (title, message, type, approval_id, project_id)
            VALUES (?, ?, 'SUCCESS', ?, ?)
        """, (
            f"APPROVAL ACCORDED: {approval['approval_code']}",
            f"{approval['approval_code']} ({approval['approval_type']}) has been officially APPROVED!",
            approval_id,
            approval['project_id']
        ))
    elif new_status == 'Rejected':
        cursor.execute("""
            INSERT INTO notifications (title, message, type, approval_id, project_id)
            VALUES (?, ?, 'URGENT', ?, ?)
        """, (
            f"APPLICATION REJECTED: {approval['approval_code']}",
            f"{approval['approval_code']} was rejected by authority. Review shortfall remarks.",
            approval_id,
            approval['project_id']
        ))

    conn.commit()
    conn.close()
    # Status is already saved. Submission mail is event-driven (not the deadline scheduler)
    # so a SMTP failure cannot roll the transition back.
    if new_status == 'Submitted' and old_status != 'Submitted':
        try:
            mail.notify_submission_after_commit(approval_id)
        except Exception:
            pass
    return jsonify({
        'success': True,
        'approval_id': approval_id,
        'old_status': old_status,
        'new_status': new_status,
        'message': f"Status updated to '{new_status}' successfully"
    })


@app.route('/api/approvals/<int:approval_id>/assign', methods=['PATCH'])
def assign_approval(approval_id):
    """Assign or reassign one or more people to an approval."""
    from assignees import set_assignees, ensure_assignee_schema, list_assignees
    conn = get_db_connection()
    cursor = conn.cursor()
    ensure_assignee_schema(conn)

    approval = cursor.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if not approval:
        conn.close()
        return jsonify({'error': 'Approval not found'}), 404

    data = request.json or {}
    raw_ids = data.get('assigned_to_ids')
    if raw_ids is None:
        single = data.get('assigned_to_id')
        raw_ids = [single] if single is not None else []
    assigned_by_name = g.user['name']
    user_name = g.user['name']
    user_role = g.user['role']
    reassign_notes = data.get('remarks', '')

    old_assignee = approval['assigned_to_name'] or 'Unassigned'
    try:
        primary, people = set_assignees(conn, approval_id, raw_ids, assigned_by_name=assigned_by_name)
    except ValueError as exc:
        conn.close()
        return jsonify({'error': str(exc)}), 400
    assigned_to_name = ', '.join(p['name'] for p in people) if people else 'Unassigned'

    details = f"Reassigned from '{old_assignee}' to '{assigned_to_name}'."
    if reassign_notes:
        details += f" Instructions: {reassign_notes}"

    cursor.execute("""
        INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value)
        VALUES (?, ?, ?, ?, 'ASSIGNMENT', ?, ?, ?)
    """, (approval_id, approval['project_id'], user_name, user_role, details, old_assignee, assigned_to_name))

    if people:
        cursor.execute("""
            INSERT INTO notifications (title, message, type, approval_id, project_id)
            VALUES (?, ?, 'INFO', ?, ?)
        """, (
            f"TASK ASSIGNED: {approval['approval_code']}",
            f"{approval['approval_code']} ({approval['approval_type']}) assigned to {assigned_to_name} by {assigned_by_name}.",
            approval_id,
            approval['project_id']
        ))

    conn.commit()
    assignees = list_assignees(conn, approval_id)
    conn.close()
    return jsonify({
        'success': True,
        'message': f"Assigned to {assigned_to_name} successfully",
        'assignees': assignees,
        'assigned_to_ids': [p['id'] for p in assignees],
    })


@app.route('/api/approvals/<int:approval_id>/internal-review', methods=['POST'])
def internal_review(approval_id):
    """ServiceNow style internal review progression."""
    conn = get_db_connection()
    cursor = conn.cursor()

    approval = cursor.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if not approval:
        conn.close()
        return jsonify({'error': 'Approval not found'}), 404

    data = request.json or {}
    review_status = data.get('internal_review_status', 'Pending Review')
    # The reviewer is the signed-in user performing the review.
    reviewer_id = g.user['id']
    reviewer_name = g.user['name']
    comments = data.get('internal_review_comments', '')
    comments = comments.strip() if isinstance(comments, str) else ''
    user_name = g.user['name']
    user_role = g.user['role']

    # Only the real review outcomes can be recorded ('None' is the "not reviewed yet" default).
    if review_status not in workflow.REVIEW_STATUSES[1:]:
        conn.close()
        return jsonify({'error': f"Invalid review status '{review_status}'. Must be one of {list(workflow.REVIEW_STATUSES[1:])}",
                        'field': 'internal_review_status'}), 400
    # Asking for changes without saying what to change is of no use to the person who must act.
    if review_status == 'Changes Requested' and len(comments) < 3:
        conn.close()
        return jsonify({'error': 'Enter the changes that are required.', 'field': 'internal_review_comments'}), 400
    if approval['current_status'] in workflow.CLOSED_STATUSES:
        conn.close()
        return jsonify({'error': f"{workflow.indefinite_article(approval['current_status']).capitalize()} {approval['current_status']} approval is closed, so its internal review can no longer be changed."}), 409

    cursor.execute("""
        UPDATE approvals SET
            internal_review_status = ?,
            internal_reviewer_id = ?,
            internal_reviewer_name = ?,
            internal_review_comments = ?,
            internal_review_at = CURRENT_TIMESTAMP,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (review_status, reviewer_id, reviewer_name, comments, approval_id))
    # The approvals row holds only the latest decision; every decision is kept as history.
    cursor.execute("""
        INSERT INTO approval_reviews (approval_id, review_status, comments, reviewer_id, reviewer_name, reviewer_role)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (approval_id, review_status, comments, reviewer_id, reviewer_name, user_role))

    cursor.execute("""
        INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value)
        VALUES (?, ?, ?, ?, 'INTERNAL_REVIEW', ?, ?, ?)
    """, (
        approval_id,
        approval['project_id'],
        user_name,
        user_role,
        f"Internal Review updated to '{review_status}': {comments}",
        approval['internal_review_status'],
        review_status
    ))

    # The sign-off drives the workflow: changes requested send a ready-to-submit approval back to
    # Documents Pending, and the people working on it are told about the decision.
    today = app_today()
    status_note = ''
    if review_status == 'Changes Requested' and approval['current_status'] == 'Ready for Submission':
        cursor.execute("""
            UPDATE approvals SET current_status = 'Documents Pending',
                   remarks = TRIM(COALESCE(remarks, '') || ?), updated_at = CURRENT_TIMESTAMP WHERE id = ?
        """, (f"\n[{today.isoformat()} - {user_name} ({user_role})]: Status changed from Ready for Submission to "
              f"Documents Pending. Remarks: Internal review requested changes: {comments}", approval_id))
        cursor.execute("""
            INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value)
            VALUES (?, ?, ?, ?, 'STATUS_CHANGE', ?, 'Ready for Submission', 'Documents Pending')
        """, (approval_id, approval['project_id'], user_name, user_role,
              "Workflow status moved back to 'Documents Pending' because the internal review requested changes."))
        status_note = ' The approval moved back to Documents Pending.'
    if review_status in ('Review Approved', 'Changes Requested'):
        approved = review_status == 'Review Approved'
        users = load_users(conn)
        create_notifications(
            conn, approval_id, approval['project_id'],
            f"{'REVIEW SIGNED OFF' if approved else 'CHANGES REQUESTED'}: {approval['approval_code']}",
            (f"{reviewer_name} signed off on the internal legal review of {approval['approval_code']} "
             f"({approval['approval_type']}); it can now be submitted."
             if approved else
             f"{reviewer_name} requested changes to {approval['approval_code']} ({approval['approval_type']}): {comments}"
             f"{status_note}"),
            'SUCCESS' if approved else 'WARNING', approval_recipients(approval, users, conn=conn), today=today)

    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Internal review status updated' + status_note,
                    'internal_review_status': review_status})


# ============================================================================
# 5. DOCUMENT REPOSITORY APIS
# ============================================================================

# ----------------------------------------------------------------------------
# Document files: what is stored, what may be shown inline, and how it is downloaded.
#
# Uploads are never executed or rendered by the application. Only a genuine PDF, PNG or JPEG
# (the file's own first bytes must match, not just its extension) is ever sent inline; every
# other file is offered as an attachment. Nothing here creates, changes or deletes files
# except the upload itself, which only ever adds a new file.
# ----------------------------------------------------------------------------
DOCUMENT_CATEGORIES = (
    'Application Forms', 'Building Plans', 'NOCs', 'Registration Certificates',
    'Approval Letters', 'Supporting Documents', 'Renewal Documents',
)
MAX_DOCUMENT_TITLE_LENGTH = 200
MAX_STORED_NAME_LENGTH = 150
FILE_UNAVAILABLE_MESSAGE = 'The file for this document is not available on the server.'

# Preview kind -> (MIME type, extensions that are accepted for it)
_INLINE_FORMATS = {
    'pdf': ('application/pdf', ('pdf',)),
    'png': ('image/png', ('png',)),
    'jpeg': ('image/jpeg', ('jpg', 'jpeg')),
}
_FORMAT_LABELS = {'pdf': 'PDF', 'png': 'PNG image', 'jpeg': 'JPEG image'}
# MIME type advertised on downloads (always sent as an attachment). Anything not listed, including
# HTML, SVG and script files, is sent as application/octet-stream.
_DOWNLOAD_TYPES = {
    'pdf': 'application/pdf', 'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
    'doc': 'application/msword',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'xls': 'application/vnd.ms-excel',
    'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'dwg': 'application/acad', 'txt': 'text/plain', 'csv': 'text/csv', 'zip': 'application/zip',
}
# Files that had to be given a different stored name because that name was already taken carry a
# marker made of characters secure_filename() never lets through, so it can never be confused
# with part of a user's file name.
_COPY_MARKER = r'(?:~[0-9a-f]{8}~_)?'


def file_extension(name):
    """Lower-case extension without the dot, or '' when there is none."""
    if not name or '.' not in name:
        return ''
    return name.rsplit('.', 1)[-1].lower()


def sniff_format(head):
    """'pdf', 'png' or 'jpeg' when the first bytes of a file are that format's signature, else None."""
    if b'%PDF-' in head[:1024]:
        return 'pdf'
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'jpeg'
    return None


def original_filename(doc):
    """The file name the user uploaded: the stored name without the document-code prefix."""
    stored = doc['file_path'] or ''
    stripped = re.sub('^' + re.escape(doc['document_code'] or '') + '_' + _COPY_MARKER, '', stored)
    return stripped or stored or 'document'


def stored_file_path(stored_name):
    """Absolute path of a stored document file, or None when the name is unusable, would point
    outside the uploads folder, or the file does not exist. Never creates anything."""
    if not stored_name or stored_name in ('.', '..') or os.path.basename(stored_name) != stored_name:
        return None
    root = os.path.normcase(os.path.realpath(app.config['UPLOAD_FOLDER']))
    path = os.path.realpath(os.path.join(app.config['UPLOAD_FOLDER'], stored_name))
    if os.path.normcase(os.path.dirname(path)) != root or not os.path.isfile(path):
        return None
    return path


def describe_document_file(doc):
    """How a document's file can be shown. Returns (info, path, mime); path and mime are None
    unless it can be shown inline. info['mode'] is one of:
      'pdf' / 'image'  genuine file, can be shown inline
      'unsupported'    a type the application does not preview (DOCX, XLSX, DWG, ...): download only
      'invalid'        named like a PDF/image but its content is not: download only, never shown
      'unavailable'    the file is missing or unreadable
    Reads at most the first kilobyte of the file."""
    name = original_filename(doc)
    ext = file_extension(name)
    info = {'file_available': False, 'filename': name, 'extension': ext.upper()}
    path = stored_file_path(doc['file_path'])
    if path is None:
        info.update(mode='unavailable', reason=FILE_UNAVAILABLE_MESSAGE)
        return info, None, None
    try:
        with open(path, 'rb') as handle:
            head = handle.read(1024)
    except OSError:
        info.update(mode='unavailable', reason=FILE_UNAVAILABLE_MESSAGE)
        return info, None, None
    info['file_available'] = True
    kind = sniff_format(head)
    if kind and ext in _INLINE_FORMATS[kind][1]:
        mime = _INLINE_FORMATS[kind][0]
        info.update(mode='pdf' if kind == 'pdf' else 'image', mime=mime)
        return info, path, mime
    claimed = next((k for k, (_, exts) in _INLINE_FORMATS.items() if ext in exts), None)
    if claimed:
        info.update(mode='invalid', reason=(
            f"This file is named .{ext.upper()} but its content is not a valid {_FORMAT_LABELS[claimed]}, "
            "so it cannot be previewed. You can still download it."))
    else:
        label = f'.{ext.upper()} files' if ext else 'This file type'
        info.update(mode='unsupported', reason=f"Preview is not available for {label}. Download the file to open it.")
    return info, None, None


def public_document(row):
    """A document row for API responses: the stored file name stays on the server, and the
    caller is told whether the file is actually there."""
    item = dict(row)
    item['file_available'] = stored_file_path(item.pop('file_path', None)) is not None
    return item


@app.errorhandler(413)
def request_too_large(error):
    if request.path.startswith('/api/'):
        return jsonify({'error': 'The file is too large. The maximum upload size is 50 MB.'}), 413
    return error


def deny_unless_project_location(conn, project_id):
    """403 when the signed-in user may not access documents for this project (location scope,
    every role). Returns None when access is allowed."""
    from locations import ensure_location_schema, user_may_receive_for_project
    ensure_location_schema(conn)
    if user_may_receive_for_project(conn, g.user['id'], g.user['role'], project_id):
        return None
    return forbidden('This project is outside your assigned locations.')


@app.route('/api/documents', methods=['GET', 'POST'])
def manage_documents():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'GET':
        from locations import ensure_location_schema, projects_location_clause
        ensure_location_schema(conn)
        project_id = request.args.get('project_id')
        approval_id = request.args.get('approval_id')
        category = request.args.get('category')
        authority = request.args.get('authority')
        verification_status = request.args.get('verification_status')
        search = request.args.get('search', '').strip()

        query = """
            SELECT 
                d.*,
                p.name as project_name, p.code as project_code,
                a.approval_code, a.approval_type, a.reference_number,
                auth.code as authority_code
            FROM documents d
            JOIN projects p ON d.project_id = p.id
            LEFT JOIN approvals a ON d.approval_id = a.id
            LEFT JOIN authorities auth ON auth.id = a.authority_id
            WHERE 1=1
        """
        params = []

        # Non–Legal Manager users only see documents for projects in their assigned locations.
        loc_sql, loc_params = projects_location_clause(conn, g.user['id'], g.user['role'], alias='p')
        query += loc_sql
        params.extend(loc_params)

        if project_id:
            try:
                pid = int(project_id)
            except (TypeError, ValueError):
                conn.close()
                return _json_error('Invalid project_id', 400, field='project_id')
            denied = deny_unless_project_location(conn, pid)
            if denied:
                conn.close()
                return denied
            query += " AND d.project_id = ?"
            params.append(pid)
        if approval_id:
            query += " AND d.approval_id = ?"
            params.append(approval_id)
        if category:
            query += " AND d.category = ?"
            params.append(category)
        if authority:
            query += " AND d.authority_name = ?"
            params.append(authority)
        if verification_status:
            query += " AND d.verification_status = ?"
            params.append(verification_status)
        if search:
            query += """ AND (
                d.title LIKE ? OR 
                d.document_code LIKE ? OR 
                p.name LIKE ? OR 
                d.uploaded_by LIKE ? OR 
                d.category LIKE ? OR
                d.authority_name LIKE ?
            )"""
            s = f"%{search}%"
            params.extend([s, s, s, s, s, s])

        query += " ORDER BY d.id DESC"
        rows = cursor.execute(query, params).fetchall()
        conn.close()
        return jsonify([public_document(r) for r in rows])

    elif request.method == 'POST':
        try:
            return _upload_document(conn)
        finally:
            conn.close()


def _json_error(message, status, **extra):
    return jsonify({'error': message, **extra}), status


def _clean_text(value):
    return value.strip() if isinstance(value, str) else ''


def _remove_quietly(path):
    """Removes a file that this request itself just created (never an existing one)."""
    try:
        os.remove(path)
    except OSError:
        pass


def _upload_document(conn):
    """POST /api/documents: stores one uploaded file and registers it.

    The upload must carry a real file. Nothing is written (no file, no database row) unless every
    check passes, and an existing file is never overwritten."""
    cursor = conn.cursor()
    body = request.get_json(silent=True) or {}

    def field(name, default=''):
        value = request.form.get(name)
        if value is None:
            value = body.get(name)
        return default if value is None else value

    # --- what the document belongs to, and whether this user may add to it ---
    try:
        project_id = int(field('project_id', ''))
    except (TypeError, ValueError):
        return _json_error('project_id is required', 400, field='project_id')

    approval_id = None
    raw_approval = field('approval_id', '')
    # A document can belong to a renewal. It is then also attached to the renewal's approval.
    renewal_id = None
    raw_renewal = field('renewal_id', '')
    if raw_renewal not in ('', None):
        try:
            renewal_id = int(raw_renewal)
        except (TypeError, ValueError):
            return _json_error('renewal_id must be a number', 400, field='renewal_id')
        renewal = cursor.execute("SELECT approval_id, status FROM renewals WHERE id = ?", (renewal_id,)).fetchone()
        if renewal is None:
            return _json_error('Renewal not found', 404)
        if renewal['status'] not in ('Initiated', 'Submitted', 'Under Review', 'Clarification Required'):
            return _json_error(f"This renewal is {renewal['status']}; documents can no longer be added to it.", 409)
        if raw_approval not in ('', None) and str(raw_approval) != str(renewal['approval_id']):
            return _json_error('That renewal belongs to a different approval.', 400, field='renewal_id')
        raw_approval = renewal['approval_id']
    if raw_approval not in ('', None):
        try:
            approval_id = int(raw_approval)
        except (TypeError, ValueError):
            return _json_error('approval_id must be a number', 400, field='approval_id')
        # A Legal Executive may attach documents only to approvals assigned to them.
        target = cursor.execute(
            "SELECT id, assigned_to_id FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        if target is None:
            return _json_error('Approval not found', 404)
        if not is_privileged():
            denied = deny_unless_assignee(target)
            if denied:
                return denied

    if cursor.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
        return _json_error('Project not found', 404, field='project_id')
    denied_loc = deny_unless_project_location(conn, project_id)
    if denied_loc:
        return denied_loc

    title = _clean_text(field('title'))
    if not title:
        return _json_error('Document title is required', 400, field='title')
    if len(title) > MAX_DOCUMENT_TITLE_LENGTH:
        return _json_error(f'Document title must be {MAX_DOCUMENT_TITLE_LENGTH} characters or fewer', 400, field='title')
    category = _clean_text(field('category', 'Renewal Documents' if renewal_id else 'Supporting Documents')) \
        or ('Renewal Documents' if renewal_id else 'Supporting Documents')
    if category not in DOCUMENT_CATEGORIES:
        return _json_error('Unknown document category', 400, field='category')
    authority_name = _clean_text(field('authority_name'))
    version = _clean_text(field('version', 'v1.0')) or 'v1.0'

    # --- the file itself ---
    upload = request.files.get('file')
    if upload is None or not upload.filename:
        return _json_error('Choose a file to upload. A document cannot be registered without its file.', 400, field='file')

    raw_name = upload.filename
    safe_name = secure_filename(raw_name)
    raw_ext = secure_filename(raw_name.rsplit('.', 1)[-1]).lower() if '.' in raw_name else ''
    if '.' not in safe_name and raw_ext:
        # The name was lost in cleaning (for example it was not in Latin letters); keep the extension.
        safe_name = f'document.{raw_ext}' if safe_name in ('', raw_ext) else f'{safe_name}.{raw_ext}'
    if not safe_name:
        return _json_error('The file name cannot be used. Rename the file using letters and numbers and try again.', 400, field='file')
    if len(safe_name) > MAX_STORED_NAME_LENGTH:
        # Shorten an over-long name but keep its extension.
        dot = safe_name.rfind('.')
        suffix = safe_name[dot:] if 0 <= dot and len(safe_name) - dot <= 20 else ''
        safe_name = safe_name[:MAX_STORED_NAME_LENGTH - len(suffix)] + suffix
    ext = file_extension(safe_name)

    head = upload.stream.read(1024)
    upload.stream.seek(0)
    if not head:
        return _json_error('The selected file is empty.', 400, field='file')
    # A file named like a PDF or image must really be one; its extension alone is not trusted.
    claimed = next((kind for kind, (_, exts) in _INLINE_FORMATS.items() if ext in exts), None)
    if claimed and sniff_format(head) != claimed:
        return _json_error(
            f"The file is named .{ext.upper()} but its content is not a valid {_FORMAT_LABELS[claimed]}. "
            "Check that you selected the right file.", 400, field='file')

    # --- store it. Exclusive creation: an existing file is never overwritten. ---
    max_doc = cursor.execute("SELECT MAX(id) FROM documents").fetchone()
    doc_code = f"DOC-2026-{(max_doc[0] or 0) + 1:03d}"
    saved_name = save_path = None
    for attempt in range(3):
        candidate = f"{doc_code}_{safe_name}" if attempt == 0 else f"{doc_code}_~{uuid.uuid4().hex[:8]}~_{safe_name}"
        candidate_path = os.path.join(app.config['UPLOAD_FOLDER'], candidate)
        try:
            out = open(candidate_path, 'xb')
        except FileExistsError:
            continue
        except OSError:
            app.logger.exception('Could not create the upload file')
            return _json_error('The file could not be saved. Nothing was stored.', 500)
        try:
            with out:
                shutil.copyfileobj(upload.stream, out)
        except OSError:
            _remove_quietly(candidate_path)
            app.logger.exception('Could not write the upload file')
            return _json_error('The file could not be saved. Nothing was stored.', 500)
        saved_name, save_path = candidate, candidate_path
        break
    if saved_name is None:
        return _json_error('The file could not be saved. Nothing was stored.', 500)

    size_bytes = os.path.getsize(save_path)
    file_size_str = f"{round(size_bytes / (1024 * 1024), 2)} MB" if size_bytes > 1024 * 1024 else f"{round(size_bytes / 1024, 1)} KB"
    # The uploader is the signed-in user, never a name supplied by the client.
    uploaded_by = g.user['name']
    uploaded_by_role = g.user['role']

    try:
        cursor.execute("""
            INSERT INTO documents (
                document_code, title, project_id, approval_id, authority_name, category,
                document_type, file_path, file_size, version, uploaded_by, verification_status, renewal_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?)
        """, (doc_code, title, project_id, approval_id, authority_name, category,
              ext.upper() or 'FILE', saved_name, file_size_str, version, uploaded_by, renewal_id))
        new_doc_id = cursor.lastrowid
        cursor.execute("""
            INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, new_value)
            VALUES (?, ?, ?, ?, 'DOCUMENT_UPLOAD', ?, ?)
        """, (approval_id, project_id, uploaded_by, uploaded_by_role,
              f"Uploaded statutory document '{title}' ({doc_code}) in category '{category}'.", doc_code))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        _remove_quietly(save_path)
        return _json_error('Another document was registered at the same moment. Please try again.', 409)
    except Exception:
        conn.rollback()
        _remove_quietly(save_path)
        app.logger.exception('Document upload failed')
        return _json_error('The document could not be saved. Nothing was stored.', 500)

    return jsonify({
        'success': True,
        'id': new_doc_id,
        'document_code': doc_code,
        'filename': safe_name,
        'message': 'Document uploaded and registered successfully'
    }), 201


def _audit_document_access(conn, doc, action, verb):
    """Record that a document was downloaded or opened. Reads the document's own file only; the
    contents are never written to the audit history. `conn` is None to use a short-lived connection."""
    own = conn is None
    if own:
        conn = get_db_connection()
    try:
        approval = None
        if doc['approval_id']:
            row = conn.execute("SELECT id, approval_code, project_id FROM approvals WHERE id = ?", (doc['approval_id'],)).fetchone()
            approval = row
        audit.record(conn, action, f"{verb} document '{doc['title']}' ({doc['document_code']}).", 'DOCUMENT',
                     entity_type='document', entity_id=doc['id'], entity_label=doc['document_code'],
                     approval=approval, project_id=doc['project_id'])
        conn.commit()
    finally:
        if own:
            conn.close()


@app.route('/api/documents/<int:doc_id>/download', methods=['GET'])
def download_document(doc_id):
    """Sends the stored file exactly as uploaded, as an attachment, under its original name
    (extension and letter case kept). Reading only: it never creates or changes a file."""
    conn = get_db_connection()
    doc = conn.execute("SELECT id, document_code, title, file_path, approval_id, project_id FROM documents WHERE id = ?",
                       (doc_id,)).fetchone()
    if not doc:
        conn.close()
        return _json_error('Document not found', 404)
    denied = deny_unless_project_location(conn, doc['project_id'])
    if denied:
        conn.close()
        return denied

    path = stored_file_path(doc['file_path'])
    if path is None:
        conn.close()
        return _json_error(FILE_UNAVAILABLE_MESSAGE, 404)

    _audit_document_access(conn, doc, 'DOCUMENT_DOWNLOADED', 'Downloaded')
    conn.close()
    name = original_filename(doc)
    mime = _DOWNLOAD_TYPES.get(file_extension(name), 'application/octet-stream')
    return send_file(path, mimetype=mime, as_attachment=True, download_name=name, conditional=True)


@app.route('/api/documents/<int:doc_id>/preview', methods=['GET'])
def preview_document(doc_id):
    """Describes how a document can be previewed (document details plus a 'preview' block).
    It never returns file contents. When the file is a genuine PDF or image,
    preview.content_url points at the inline-content route below."""
    conn = get_db_connection()
    doc = conn.execute("""
        SELECT d.*, p.name as project_name, a.approval_type, a.reference_number
        FROM documents d
        JOIN projects p ON d.project_id = p.id
        LEFT JOIN approvals a ON d.approval_id = a.id
        WHERE d.id = ?
    """, (doc_id,)).fetchone()
    if not doc:
        conn.close()
        return _json_error('Document not found', 404)
    denied = deny_unless_project_location(conn, doc['project_id'])
    conn.close()
    if denied:
        return denied

    info, _path, _mime = describe_document_file(doc)
    _audit_document_access(None, doc, 'DOCUMENT_VIEWED', 'Opened the preview of')
    if info['mode'] in ('pdf', 'image'):
        info['content_url'] = f'/api/documents/{doc_id}/preview/content'
    res = public_document(doc)
    res['preview'] = info
    return jsonify(res)


@app.route('/api/documents/<int:doc_id>/preview/content', methods=['GET'])
def preview_document_content(doc_id):
    """The document's own bytes, shown inline, only for a genuine PDF, PNG or JPEG. The content
    type comes from the verified format, never from the upload, and nosniff stops a browser from
    reinterpreting it. Every other file is refused here and can only be downloaded."""
    conn = get_db_connection()
    doc = conn.execute("SELECT id, document_code, file_path, project_id FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if not doc:
        conn.close()
        return _json_error('Document not found', 404)
    denied = deny_unless_project_location(conn, doc['project_id'])
    conn.close()
    if denied:
        return denied

    info, path, mime = describe_document_file(doc)
    if path is None:
        return _json_error(info['reason'], 404 if not info['file_available'] else 415)

    response = send_file(path, mimetype=mime, as_attachment=False, download_name=info['filename'], conditional=True)
    response.headers['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'self'"
    return response


@app.route('/api/documents/<int:doc_id>/verify', methods=['PATCH'])
def verify_document(doc_id):
    """Verifies, rejects, or undoes verification of a document (Legal Manager action)."""
    conn = get_db_connection()
    cursor = conn.cursor()

    doc = cursor.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if not doc:
        conn.close()
        return jsonify({'error': 'Document not found'}), 404
    denied = deny_unless_project_location(conn, doc['project_id'])
    if denied:
        conn.close()
        return denied

    data = request.json or {}
    status = data.get('verification_status')  # 'Verified', 'Rejected', or 'Pending' (undo)
    if status not in ('Verified', 'Rejected', 'Pending'):
        conn.close()
        return jsonify({'error': 'Invalid verification status'}), 400

    old_status = doc['verification_status'] or 'Pending'
    if status == old_status:
        conn.close()
        return jsonify({'error': f'Document is already {status}.'}), 409

    remarks = (data.get('verification_remarks') or '').strip()
    undoing = status == 'Pending' and old_status in ('Verified', 'Rejected')
    if status == 'Rejected' and not remarks:
        conn.close()
        return jsonify({'error': 'Remarks are required when rejecting a document.'}), 400
    if undoing and not remarks:
        conn.close()
        return jsonify({'error': 'Remarks are required when undoing document verification.'}), 400

    verified_by = g.user['name'] if status != 'Pending' else None

    if status == 'Pending':
        cursor.execute("""
            UPDATE documents SET
                verification_status = ?,
                verified_by = NULL,
                verification_date = NULL,
                verification_remarks = ?
            WHERE id = ?
        """, (status, remarks, doc_id))
        action_type = 'DOCUMENT_UNVERIFIED'
        summary = (
            f"Undid verification on '{doc['title']}' ({doc['document_code']}): "
            f"{old_status} → Pending. Remarks: {remarks}"
        )
    else:
        cursor.execute("""
            UPDATE documents SET
                verification_status = ?,
                verified_by = ?,
                verification_date = CURRENT_TIMESTAMP,
                verification_remarks = ?
            WHERE id = ?
        """, (status, verified_by, remarks, doc_id))
        action_type = 'DOCUMENT_VERIFIED'
        summary = (
            f"Document '{doc['title']}' ({doc['document_code']}) marked as {status} "
            f"(was {old_status}). Remarks: {remarks or '—'}"
        )

    # Keep the approval timeline in sync.
    cursor.execute("""
        INSERT INTO activity_logs (
            approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        doc['approval_id'],
        doc['project_id'],
        g.user['name'],
        g.user['role'],
        action_type,
        summary,
        old_status,
        status,
    ))

    approval_row = None
    if doc['approval_id']:
        approval_row = cursor.execute(
            "SELECT id, approval_code, project_id FROM approvals WHERE id = ?",
            (doc['approval_id'],),
        ).fetchone()
    audit.record(
        conn,
        action_type,
        summary,
        'DOCUMENT',
        entity_type='document',
        entity_id=doc_id,
        entity_label=doc['document_code'],
        approval=approval_row,
        project_id=doc['project_id'],
        old_value=old_status,
        new_value=status,
    )

    conn.commit()
    conn.close()
    msg = 'Document verification undone' if undoing else f'Document marked as {status}'
    return jsonify({'success': True, 'message': msg, 'old_status': old_status, 'verification_status': status})


@app.route('/api/documents/<int:doc_id>', methods=['DELETE'])
def delete_document(doc_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    doc = cursor.execute("""
        SELECT d.id, d.uploaded_by, d.title, d.document_code, d.approval_id, d.project_id, a.assigned_to_id, a.approval_code
        FROM documents d LEFT JOIN approvals a ON d.approval_id = a.id
        WHERE d.id = ?
    """, (doc_id,)).fetchone()
    if not doc:
        conn.close()
        return jsonify({'error': 'Document not found'}), 404
    # A Legal Executive may delete only documents they uploaded or that belong to their approvals.
    if not is_privileged() and doc['uploaded_by'] != g.user['name'] and doc['assigned_to_id'] != g.user['id']:
        conn.close()
        return forbidden('You can only delete documents you uploaded or that belong to your approvals.')
    cursor.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    audit.record(conn, 'DOCUMENT_DELETED', f"Deleted document '{doc['title']}' ({doc['document_code']}), uploaded by {doc['uploaded_by']}.",
                 'DOCUMENT', entity_type='document', entity_id=doc_id, entity_label=doc['document_code'],
                 approval={'id': doc['approval_id'], 'approval_code': doc['approval_code'], 'project_id': doc['project_id']}
                 if doc['approval_id'] else None, project_id=doc['project_id'])
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Document deleted successfully'})


# ============================================================================
# 6. DEADLINES AND RENEWALS APIS
# ============================================================================

@app.route('/api/deadlines', methods=['GET'])
def get_deadlines():
    """
    Returns prioritized deadlines categorized by:
    - Submission Delayed (not filed by the official submission deadline)
    - Submission Due Soon (unfiled, deadline within 30 days)
    - Approvals awaiting follow-up (>25 days with the authority)
    - Renewal Tracker buckets: overdue / due soon / upcoming / expired certificates
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    curr_date = today_str()
    curr_dt = datetime.strptime(curr_date, "%Y-%m-%d")
    today = curr_dt.date()
    deadline_loc_sql, deadline_loc_params = location_scope_projects(conn, 'p')

    # Fetch all active approvals with dates (only in the user's locations / city)
    rows = cursor.execute(f"""
        SELECT 
            a.*,
            p.name as project_name, p.code as project_code,
            auth.code as authority_code, CASE WHEN auth.code = 'CUSTOM' THEN COALESCE(NULLIF(a.authority_name, ''), auth.short_name) ELSE auth.short_name END as authority_short_name, auth.portal_name
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE 1=1{deadline_loc_sql}
        ORDER BY {_DEADLINE_A} ASC
    """, deadline_loc_params).fetchall()

    overdue_list = []
    upcoming_list = []
    followup_list = []
    renewals_list = []
    renewal_overdue = []
    renewal_due_soon = []
    renewal_upcoming = []
    expired_certificates = []

    # Context shown beside each item: verified dates, the renewal in progress, expedite state.
    verified = workflow.verification_map(conn, rows)
    renewal_filed = workflow.renewal_filed_ids(conn)
    active_renewals = {}
    for rn in cursor.execute("""
            SELECT id, approval_id, renewal_code, status, cycle_number FROM renewals
            WHERE status IN ('Initiated', 'Submitted', 'Under Review', 'Clarification Required')"""):
        active_renewals[rn['approval_id']] = dict(rn)
    pending_expedites = {e['approval_id'] for e in cursor.execute(
        "SELECT approval_id FROM expedite_requests WHERE status = 'Pending'")}

    for r in rows:
        item = dict(r)
        status = item['current_status']
        item['date_verification'] = verified.get(item['id'], {})
        item['active_renewal'] = active_renewals.get(item['id'])
        item['expedite_pending'] = item['id'] in pending_expedites

        # 1. Submission Delayed / Due Soon — only unfiled applications vs official deadline.
        delayed = workflow.submission_delay_days(item, today)
        if delayed is not None:
            item['days_overdue'] = delayed
            item['days_remaining'] = -delayed
            item['urgency'] = 'OVERDUE'
            overdue_list.append(item)
        else:
            due_soon = workflow.submission_due_soon_days(item, today, 30)
            if due_soon is not None:
                item['days_remaining'] = due_soon
                item['urgency'] = 'CRITICAL' if due_soon <= 7 else ('HIGH' if due_soon <= 15 else 'MEDIUM')
                upcoming_list.append(item)

        # 2. Approvals awaiting follow-up: already filed, waiting on the authority
        sub_dt = parse_iso_date(item.get('submission_date'))
        if status in ('Submitted', 'Under Review', 'Clarification Required') and sub_dt:
            sub_days = (curr_dt - sub_dt).days
            if sub_days >= workflow.FOLLOWUP_DAYS:
                item['days_pending_with_authority'] = sub_days
                followup_list.append(item)

        # 3. Renewal Tracker (Approved / Expired certificates only)
        watch = workflow.renewal_watch(item, today, item['id'] in renewal_filed)
        if watch:
            item['days_to_expiry'] = watch['days_left']
            item['renewal_basis'] = watch['basis']
            item['renewal_basis_label'] = watch['basis_label']
            item['renewal_basis_date'] = watch['basis_date']
            bucket = workflow.categorize_renewal_watch(watch)
            item['renewal_category'] = bucket
            renewals_list.append(item)
            if bucket == 'expired':
                expired_certificates.append(item)
            elif bucket == 'overdue':
                renewal_overdue.append(item)
            elif bucket == 'due_soon':
                renewal_due_soon.append(item)
            elif bucket == 'upcoming':
                renewal_upcoming.append(item)

    conn.close()

    return jsonify({
        'as_of_date': curr_date,
        # The thresholds behind the card labels, so the wording on screen always matches the rule.
        'followup_days': workflow.FOLLOWUP_DAYS,
        'renewal_window_days': workflow.RENEWAL_WINDOW_DAYS,
        'renewal_due_soon_days': workflow.RENEWAL_DUE_SOON_DAYS,
        'summary': {
            'total_overdue': len(overdue_list),
            'total_upcoming': len(upcoming_list),
            'total_followup_needed': len(followup_list),
            'total_renewals_due': len(renewals_list),
            'renewal_overdue': len(renewal_overdue),
            'renewal_due_soon': len(renewal_due_soon),
            'renewal_upcoming': len(renewal_upcoming),
            'expired_certificates': len(expired_certificates),
        },
        'overdue_applications': overdue_list,
        'upcoming_deadlines': upcoming_list,
        'awaiting_followup': followup_list,
        'renewals_due': renewals_list,
        'renewal_tracker': {
            'overdue': renewal_overdue,
            'due_soon': renewal_due_soon,
            'upcoming': renewal_upcoming,
            'expired': expired_certificates,
        },
    })


@app.route('/api/deadlines/verify', methods=['POST'])
def add_verified_deadline():
    """
    Section 6 Requirement:
    Allows authorized employees to enter verified official regulatory dates with statutory citations.

    `date_type` (optional, default 'official_deadline') says which date the entry sets:
    official_deadline, validity_expiry_date or renewal_due_date. The date on the approval is
    updated, the date it replaced is kept on the record, and every entry stays in the history.
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    data = request.json or {}
    approval_id = data.get('approval_id')
    act_ref = data.get('statutory_act_reference')
    act_ref = act_ref.strip() if isinstance(act_ref, str) else act_ref
    verified_date = data.get('verified_deadline_date')
    entered_by = g.user['name']
    user_role = g.user['role']
    notes = data.get('regulatory_notes', '')
    notes = notes.strip() if isinstance(notes, str) else ''
    date_type = data.get('date_type') or 'official_deadline'

    if not approval_id or not act_ref or not verified_date:
        conn.close()
        return jsonify({'error': 'approval_id, statutory_act_reference, and verified_deadline_date are required'}), 400
    if date_type not in workflow.REGULATORY_DATE_TYPES:
        conn.close()
        return jsonify({'error': f"date_type must be one of {list(workflow.REGULATORY_DATE_TYPES)}", 'field': 'date_type'}), 400

    parsed_verified = parse_iso_date(verified_date)
    if parsed_verified is None:
        conn.close()
        return jsonify({'error': f"Invalid date for 'verified_deadline_date': {verified_date!r}. Use the format YYYY-MM-DD."}), 400
    verified_date = parsed_verified.strftime("%Y-%m-%d")

    approval = cursor.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if not approval:
        conn.close()
        return jsonify({'error': 'Approval not found'}), 404

    denied = deny_unless_assignee(approval)
    if denied:
        conn.close()
        return denied

    # Which dates make sense for this approval, and are they consistent with its other dates?
    status = approval['current_status']
    label = workflow.DATE_LABELS[date_type]
    if date_type == 'official_deadline' and status in workflow.CLOSED_STATUSES:
        conn.close()
        return jsonify({'error': f"{workflow.indefinite_article(status).capitalize()} {status} approval no longer has an official deadline to verify."}), 409
    if date_type != 'official_deadline' and status == 'Rejected':
        conn.close()
        return jsonify({'error': 'A rejected approval has no certificate validity or renewal date.'}), 409
    submitted = approval['submission_date'] if parse_iso_date(approval['submission_date']) else None
    if date_type in ('official_deadline', 'validity_expiry_date') and submitted and verified_date < submitted:
        conn.close()
        return jsonify({'error': f"The {label.lower()} cannot be before the submission date ({submitted}).",
                        'field': 'verified_deadline_date'}), 400
    if date_type == 'renewal_due_date' and parse_iso_date(approval['validity_expiry_date']) \
            and verified_date > approval['validity_expiry_date']:
        conn.close()
        return jsonify({'error': f"The renewal due date cannot be after the validity expiry date ({approval['validity_expiry_date']}).",
                        'field': 'verified_deadline_date'}), 400
    if date_type == 'validity_expiry_date' and parse_iso_date(approval['renewal_due_date']) \
            and approval['renewal_due_date'] > verified_date:
        conn.close()
        return jsonify({'error': f"The validity expiry date cannot be before the renewal due date ({approval['renewal_due_date']}). "
                                 "Record the renewal due date first or correct it.",
                        'field': 'verified_deadline_date'}), 400

    # The source document, when one is named, must be one of this approval's documents.
    source_document_id = data.get('source_document_id') or None
    if source_document_id is not None:
        try:
            source_document_id = int(source_document_id)
        except (TypeError, ValueError):
            conn.close()
            return jsonify({'error': 'source_document_id must be a number', 'field': 'source_document_id'}), 400
        if cursor.execute("SELECT 1 FROM documents WHERE id = ? AND approval_id = ?",
                          (source_document_id, approval_id)).fetchone() is None:
            conn.close()
            return jsonify({'error': 'That document is not attached to this approval.', 'field': 'source_document_id'}), 400

    previous_date = approval[date_type]
    # Update the approval's date (the column name comes from the fixed list checked above)
    cursor.execute(f"""
        UPDATE approvals SET {date_type} = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?
    """, (verified_date, approval_id))

    # Record in verified_deadlines, with the value it replaced
    cursor.execute("""
        INSERT INTO verified_deadlines (approval_id, statutory_act_reference, entered_by, entered_date,
                                        verified_deadline_date, regulatory_notes, date_type, previous_date,
                                        entered_by_id, source_document_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (approval_id, act_ref, entered_by, today_str(), verified_date, notes, date_type, previous_date,
          g.user['id'], source_document_id))

    # Audit log
    cursor.execute("""
        INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value)
        VALUES (?, ?, ?, ?, 'DEADLINE_UPDATED', ?, ?, ?)
    """, (
        approval_id,
        approval['project_id'],
        entered_by,
        user_role,
        f"Verified {label.lower()} set to {verified_date} (was {previous_date or 'not set'}) based on '{act_ref}'. Notes: {notes}",
        previous_date,
        verified_date
    ))
    workflow.recalculate_priority(conn, approval_id, app_today())   # the date that drives priority may have moved

    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Verified statutory deadline recorded successfully',
                    'date_type': date_type, 'previous_date': previous_date})


# ============================================================================
# 7. REPORTS AND CSV EXPORT APIS
# ============================================================================

def _report_filters():
    """The optional report filters from the query string: project_id, authority_id,
    assigned_to_id, status and priority. Returns (conditions on alias `a`, parameters, the
    filters that were applied, error message or None)."""
    conds, params, applied = [], [], {}
    for arg, column in (('project_id', 'a.project_id'), ('authority_id', 'a.authority_id'),
                        ('assigned_to_id', 'a.assigned_to_id')):
        raw = request.args.get(arg, '').strip()
        if raw:
            try:
                value = int(raw)
            except ValueError:
                return None, None, None, f"'{arg}' must be a whole number."
            conds.append(f"{column} = ?")
            params.append(value)
            applied[arg] = value
    for arg, column, allowed in (('status', 'a.current_status', workflow.STATUSES),
                                 ('priority', 'a.priority', workflow.PRIORITIES)):
        raw = request.args.get(arg, '').strip()
        if raw:
            if raw not in allowed:
                return None, None, None, f"'{arg}' must be one of: {', '.join(allowed)}."
            conds.append(f"{column} = ?")
            params.append(raw)
            applied[arg] = raw
    # Every report is limited to approvals in the signed-in user's locations / city.
    allowed = _report_location_ids()
    if allowed:
        conds.append(f"a.project_id IN (SELECT id FROM projects WHERE location_id IN ({','.join('?' * len(allowed))}))")
        params.extend(allowed)
    else:
        conds.append('1=0')
    return conds, params, applied, None


def _report_location_ids():
    from locations import ensure_location_schema, user_location_ids
    conn = get_db_connection()
    try:
        ensure_location_schema(conn)
        return sorted(user_location_ids(conn, g.user['id'], g.user['role']))
    finally:
        conn.close()


def _report_project_where(applied):
    """WHERE clause + params for report rows listed per project (alias p)."""
    allowed = _report_location_ids()
    conds = [f"p.location_id IN ({','.join('?' * len(allowed))})" if allowed else '1=0']
    params = list(allowed)
    if 'project_id' in applied:
        conds.append('p.id = ?')
        params.append(applied['project_id'])
    return 'WHERE ' + ' AND '.join(conds), params


def _report_employee_where(applied):
    """WHERE clause + params for report rows listed per person (alias u): only people who work in
    one of the signed-in user's locations."""
    from locations import user_location_ids
    allowed = set(_report_location_ids())
    conn = get_db_connection()
    try:
        ids = [r['id'] for r in conn.execute("SELECT id FROM users").fetchall()
               if user_location_ids(conn, r['id'], apply_city=False) & allowed]
    finally:
        conn.close()
    conds = [f"u.id IN ({','.join('?' * len(ids))})" if ids else '1=0']
    params = list(ids)
    if 'assigned_to_id' in applied:
        conds.append('u.id = ?')
        params.append(applied['assigned_to_id'])
    return 'WHERE ' + ' AND '.join(conds), params


def _and(conds):
    """' AND c1 AND c2' (or '') for use after an existing condition or inside a JOIN ... ON."""
    return ''.join(f' AND {c}' for c in conds)


def _days_between(from_day, later_text):
    """Whole days from `from_day` (YYYY-MM-DD) to a stored date, or None when it is not a valid date."""
    later = parse_iso_date(later_text)
    start = parse_iso_date(from_day)
    return (later - start).days if later and start else None


@app.route('/api/reports/summary', methods=['GET'])
def get_reports_summary():
    """Generates the analytical reports of Section 7 plus the priority, expedite and renewal-cycle
    reports. Optional filters (project_id, authority_id, assigned_to_id, status, priority) narrow
    every report to the matching approvals."""
    conds, fparams, applied, error = _report_filters()
    if error:
        return jsonify({'error': error}), 400
    extra_on = _and(conds)
    conn = get_db_connection()
    cursor = conn.cursor()
    curr_date = today_str()
    from catalog import CANONICAL_AUTHORITY_CODES
    project_where, project_params = _report_project_where(applied)
    _canon_in = ','.join('?' * len(CANONICAL_AUTHORITY_CODES))
    if 'authority_id' in applied:
        authority_where = f'WHERE auth.id = ? AND auth.code IN ({_canon_in})'
        authority_params = [applied['authority_id'], *CANONICAL_AUTHORITY_CODES]
    else:
        authority_where = f'WHERE auth.code IN ({_canon_in})'
        authority_params = list(CANONICAL_AUTHORITY_CODES)
    employee_where, employee_params = _report_employee_where(applied)

    # 1. Project-wise approval status
    proj_report = cursor.execute(f"""
        SELECT 
            p.id, p.code, p.name, p.status as project_status, p.project_manager,
            COUNT(a.id) as total_approvals,
            SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved,
            SUM(CASE WHEN a.current_status = 'Submitted' THEN 1 ELSE 0 END) as submitted,
            SUM(CASE WHEN a.current_status = 'Under Review' THEN 1 ELSE 0 END) as under_review,
            SUM(CASE WHEN a.current_status = 'Clarification Required' THEN 1 ELSE 0 END) as clarification_req,
            SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected,
            SUM(CASE WHEN a.current_status = 'Expired' THEN 1 ELSE 0 END) as expired,
            SUM(CASE WHEN {_DEADLINE_A} < ? AND a.current_status IN ({_UNFILED_IN}) THEN 1 ELSE 0 END) as overdue
        FROM projects p
        LEFT JOIN approvals a ON p.id = a.project_id{extra_on}
        {project_where}
        GROUP BY p.id
    """, [curr_date] + fparams + project_params).fetchall()

    # 2. Authority-wise approval status (canonical seven only)
    auth_report = cursor.execute(f"""
        SELECT 
            auth.id, auth.code, auth.short_name, auth.name, auth.portal_name,
            COUNT(a.id) as total_approvals,
            SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved,
            SUM(CASE WHEN a.current_status = 'Under Review' THEN 1 ELSE 0 END) as under_review,
            SUM(CASE WHEN a.current_status = 'Clarification Required' THEN 1 ELSE 0 END) as clarification_req,
            SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected,
            SUM(CASE WHEN {_DEADLINE_A} < ? AND a.current_status IN ({_UNFILED_IN}) THEN 1 ELSE 0 END) as overdue
        FROM authorities auth
        LEFT JOIN approvals a ON auth.id = a.authority_id{extra_on}
        {authority_where}
        GROUP BY auth.id
    """, [curr_date] + fparams + authority_params).fetchall()

    # 3. Pending and Overdue Approvals
    pending_overdue = cursor.execute(f"""
        SELECT 
            a.id, a.approval_code, a.approval_type, a.reference_number, a.current_status,
            a.submission_date, a.official_deadline, a.priority, a.assigned_to_name,
            p.name as project_name, p.code as project_code,
            auth.short_name as authority_name,
            CASE 
                WHEN {_DEADLINE_A} < ? AND a.current_status IN ({_UNFILED_IN}) THEN 'Overdue'
                ELSE 'On Track'
            END as deadline_status
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required'){extra_on}
        ORDER BY {_DEADLINE_A} ASC
    """, [curr_date] + fparams).fetchall()

    # 4. Employee-wise Assigned Approvals
    emp_report = cursor.execute(f"""
        SELECT 
            u.id, u.name, u.role, u.department, u.email,
            COUNT(a.id) as total_assigned,
            SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as completed,
            SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending,
            SUM(CASE WHEN {_DEADLINE_A} < ? AND a.current_status IN ({_UNFILED_IN}) THEN 1 ELSE 0 END) as overdue
        FROM users u
        LEFT JOIN approvals a ON u.id = a.assigned_to_id{extra_on}
        {employee_where}
        GROUP BY u.id
    """, [curr_date] + fparams + employee_params).fetchall()

    # 5. Upcoming Renewals
    renewals_report = cursor.execute(f"""
        SELECT 
            a.id, a.approval_code, a.approval_type, a.reference_number, a.validity_expiry_date, a.renewal_due_date, a.current_status,
            p.name as project_name, auth.short_name as authority_name, a.assigned_to_name
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE (a.renewal_required = 1 OR a.current_status = 'Expired'){extra_on}
        ORDER BY {sql_date('a.validity_expiry_date')} ASC
    """, fparams).fetchall()

    # 6. Approval Completion History
    completion_history = cursor.execute(f"""
        SELECT 
            a.id, a.approval_code, a.approval_type, a.reference_number, a.submission_date, a.expected_approval_date, a.updated_at,
            p.name as project_name, auth.short_name as authority_name, a.assigned_to_name, a.fee_amount
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE a.current_status = 'Approved'{extra_on}
        ORDER BY a.updated_at DESC
    """, fparams).fetchall()

    # 7. Priority and escalation: open approvals, most urgent first
    priority_report = []
    for r in cursor.execute(f"""
        SELECT a.id, a.approval_code, a.approval_type, a.current_status, a.priority,
               COALESCE(a.base_priority, a.priority) AS base_priority, a.priority_reason, a.expedited,
               a.official_deadline, a.assigned_to_name, p.name AS project_name, auth.short_name AS authority_name
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required'){extra_on}
        ORDER BY CASE a.priority WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,
                 {_DEADLINE_A} ASC, a.id
    """, fparams).fetchall():
        item = dict(r)
        item['days_to_deadline'] = _days_between(curr_date, r['official_deadline'])
        item['escalated'] = bool(r['priority_reason'])
        priority_report.append(item)

    # 8. Expedite requests and how they were decided
    expedite_report = rows_to_list(cursor.execute(f"""
        SELECT e.id, e.status, e.reason, e.requested_by_name, e.requested_by_role, e.requested_at, e.requested_date,
               e.decided_by_name, e.decided_at, e.decision_remarks, e.ended_at, e.ended_reason,
               CASE WHEN e.decided_at IS NOT NULL
                    THEN ROUND(julianday(e.decided_at) - julianday(e.requested_at), 1) END AS days_to_decide,
               a.id AS approval_id, a.approval_code, a.approval_type, p.name AS project_name
        FROM expedite_requests e
        JOIN approvals a ON a.id = e.approval_id
        JOIN projects p ON a.project_id = p.id
        WHERE 1 = 1{extra_on}
        ORDER BY e.id DESC
    """, fparams).fetchall())

    # 9. Renewal cycles
    renewal_cycles_report = rows_to_list(cursor.execute(f"""
        SELECT r.id, r.renewal_code, r.cycle_number, r.status, r.authority_reference_number, r.submission_date,
               r.previous_validity_expiry_date, r.new_validity_expiry_date, r.decision_date, r.fee_amount,
               a.id AS approval_id, a.approval_code, a.approval_type, p.name AS project_name,
               auth.short_name AS authority_name
        FROM renewals r
        JOIN approvals a ON a.id = r.approval_id
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE 1 = 1{extra_on}
        ORDER BY r.id DESC
    """, fparams).fetchall())

    conn.close()

    return jsonify({
        'as_of_date': curr_date,
        'filters': applied,
        'project_report': rows_to_list(proj_report),
        'authority_report': rows_to_list(auth_report),
        'pending_overdue_report': rows_to_list(pending_overdue),
        'employee_report': rows_to_list(emp_report),
        'renewals_report': rows_to_list(renewals_report),
        'completion_history_report': rows_to_list(completion_history),
        'priority_report': priority_report,
        'expedite_report': expedite_report,
        'renewal_cycles_report': renewal_cycles_report,
    })


CSV_REPORT_TYPES = ('all_approvals', 'project_status', 'authority_status', 'pending_overdue', 'employee_assigned',
                    'upcoming_renewals', 'priority_escalation', 'expedite_requests', 'renewal_cycles')


@app.route('/api/reports/export-csv', methods=['GET'])
def export_csv_report():
    """Exports any selected report to standard RFC-4180 CSV format. The same filters as the
    on-screen reports apply. Text that a spreadsheet could read as a formula is neutralised, and
    every export is recorded in the audit history."""
    report_type = request.args.get('type', 'all_approvals')
    if report_type not in CSV_REPORT_TYPES:
        return jsonify({'error': f"Unknown report type '{report_type}'. Use one of: {', '.join(CSV_REPORT_TYPES)}."}), 400
    conds, fparams, applied, error = _report_filters()
    if error:
        return jsonify({'error': error}), 400
    extra_on = _and(conds)
    conn = get_db_connection()
    cursor = conn.cursor()
    curr_date = today_str()
    from catalog import CANONICAL_AUTHORITY_CODES
    project_where, project_params = _report_project_where(applied)
    _canon_in = ','.join('?' * len(CANONICAL_AUTHORITY_CODES))
    if 'authority_id' in applied:
        authority_where = f'WHERE auth.id = ? AND auth.code IN ({_canon_in})'
        authority_params = [applied['authority_id'], *CANONICAL_AUTHORITY_CODES]
    else:
        authority_where = f'WHERE auth.code IN ({_canon_in})'
        authority_params = list(CANONICAL_AUTHORITY_CODES)
    employee_where, employee_params = _report_employee_where(applied)

    header, table = [], []

    if report_type == 'project_status':
        rows = cursor.execute(f"""
            SELECT 
                p.code, p.name, p.status, p.project_manager, p.location,
                COUNT(a.id) as total_approvals,
                SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved,
                SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending,
                SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected,
                SUM(CASE WHEN {_DEADLINE_A} < ? AND a.current_status IN ({_UNFILED_IN}) THEN 1 ELSE 0 END) as overdue
            FROM projects p
            LEFT JOIN approvals a ON p.id = a.project_id{extra_on}
            {project_where}
            GROUP BY p.id
        """, [curr_date] + fparams + project_params).fetchall()
        header = ['Project Code', 'Project Name', 'Project Status', 'Project Manager', 'Location', 'Total Approvals', 'Approved', 'Pending', 'Rejected', 'Overdue']
        table = [[r['code'], r['name'], r['status'], r['project_manager'], r['location'], r['total_approvals'], r['approved'], r['pending'], r['rejected'], r['overdue']] for r in rows]
        filename = f"Project_Approval_Status_{curr_date}.csv"

    elif report_type == 'authority_status':
        rows = cursor.execute(f"""
            SELECT 
                auth.short_name, auth.name, auth.portal_name,
                COUNT(a.id) as total_approvals,
                SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved,
                SUM(CASE WHEN a.current_status = 'Under Review' THEN 1 ELSE 0 END) as under_review,
                SUM(CASE WHEN a.current_status = 'Clarification Required' THEN 1 ELSE 0 END) as clarification_req,
                SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected
            FROM authorities auth
            LEFT JOIN approvals a ON auth.id = a.authority_id{extra_on}
            {authority_where}
            GROUP BY auth.id
        """, fparams + authority_params).fetchall()
        header = ['Authority Code', 'Authority Name', 'Portal', 'Total Applications', 'Approved', 'Under Review', 'Clarification Required', 'Rejected']
        table = [[r['short_name'], r['name'], r['portal_name'], r['total_approvals'], r['approved'], r['under_review'], r['clarification_req'], r['rejected']] for r in rows]
        filename = f"Authority_Approval_Status_{curr_date}.csv"

    elif report_type == 'pending_overdue':
        rows = cursor.execute(f"""
            SELECT 
                a.approval_code, p.name as project_name, auth.short_name as authority, a.approval_type,
                a.reference_number, a.current_status, a.priority, a.assigned_to_name, a.submission_date, a.official_deadline
            FROM approvals a
            JOIN projects p ON a.project_id = p.id
            JOIN authorities auth ON a.authority_id = auth.id
            WHERE a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required'){extra_on}
            ORDER BY {_DEADLINE_A} ASC
        """, fparams).fetchall()
        header = ['Approval Code', 'Project', 'Authority', 'Approval Type', 'Reference Number', 'Current Status', 'Priority', 'Assigned To', 'Submission Date', 'Official Deadline']
        table = [[r['approval_code'], r['project_name'], r['authority'], r['approval_type'], r['reference_number'], r['current_status'], r['priority'], r['assigned_to_name'], reporting.fmt_day(r['submission_date']), reporting.fmt_day(r['official_deadline'])] for r in rows]
        filename = f"Pending_and_Overdue_Approvals_{curr_date}.csv"

    elif report_type == 'employee_assigned':
        rows = cursor.execute(f"""
            SELECT 
                u.name, u.role, u.department, u.email,
                COUNT(a.id) as total_assigned,
                SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as completed,
                SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending
            FROM users u
            LEFT JOIN approvals a ON u.id = a.assigned_to_id{extra_on}
            {employee_where}
            GROUP BY u.id
        """, fparams + employee_params).fetchall()
        header = ['Employee Name', 'Role', 'Department', 'Email', 'Total Assigned', 'Completed', 'Pending']
        table = [[r['name'], r['role'], r['department'], r['email'], r['total_assigned'], r['completed'], r['pending']] for r in rows]
        filename = f"Employee_Assigned_Approvals_{curr_date}.csv"

    elif report_type == 'upcoming_renewals':
        rows = cursor.execute(f"""
            SELECT a.approval_code, p.name AS project_name, auth.short_name AS authority, a.approval_type,
                   a.reference_number, a.current_status, a.validity_expiry_date, a.renewal_due_date, a.assigned_to_name,
                   (SELECT r.status FROM renewals r WHERE r.approval_id = a.id ORDER BY r.id DESC LIMIT 1) AS renewal_status
            FROM approvals a
            JOIN projects p ON a.project_id = p.id
            JOIN authorities auth ON a.authority_id = auth.id
            WHERE (a.renewal_required = 1 OR a.current_status = 'Expired'){extra_on}
            ORDER BY {sql_date('a.validity_expiry_date')} ASC
        """, fparams).fetchall()
        header = ['Approval Code', 'Project', 'Authority', 'Approval Type', 'Reference Number', 'Current Status',
                  'Validity Expiry Date', 'Renewal Due Date', 'Days to Expiry', 'Latest Renewal Status', 'Assigned To']
        table = [[r['approval_code'], r['project_name'], r['authority'], r['approval_type'], r['reference_number'],
                  r['current_status'], reporting.fmt_day(r['validity_expiry_date']), reporting.fmt_day(r['renewal_due_date']),
                  _days_between(curr_date, r['validity_expiry_date']), r['renewal_status'], r['assigned_to_name']] for r in rows]
        filename = f"Upcoming_Expiries_and_Renewals_{curr_date}.csv"

    elif report_type == 'priority_escalation':
        rows = cursor.execute(f"""
            SELECT a.approval_code, p.name AS project_name, auth.short_name AS authority, a.approval_type, a.current_status,
                   COALESCE(a.base_priority, a.priority) AS base_priority, a.priority, a.priority_reason, a.expedited,
                   a.official_deadline, a.assigned_to_name
            FROM approvals a
            JOIN projects p ON a.project_id = p.id
            JOIN authorities auth ON a.authority_id = auth.id
            WHERE a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required'){extra_on}
            ORDER BY CASE a.priority WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,
                     {_DEADLINE_A} ASC, a.id
        """, fparams).fetchall()
        header = ['Approval Code', 'Project', 'Authority', 'Approval Type', 'Current Status', 'Chosen Priority',
                  'Effective Priority', 'Escalation Reason', 'Expedited', 'Official Deadline', 'Days to Deadline', 'Assigned To']
        table = [[r['approval_code'], r['project_name'], r['authority'], r['approval_type'], r['current_status'],
                  r['base_priority'], r['priority'], r['priority_reason'], 'Yes' if r['expedited'] else 'No',
                  reporting.fmt_day(r['official_deadline']), _days_between(curr_date, r['official_deadline']), r['assigned_to_name']] for r in rows]
        filename = f"Priority_and_Escalation_{curr_date}.csv"

    elif report_type == 'expedite_requests':
        rows = cursor.execute(f"""
            SELECT a.approval_code, p.name AS project_name, e.status, e.reason, e.requested_by_name, e.requested_by_role,
                   e.requested_at, e.requested_date, e.decided_by_name, e.decided_at, e.decision_remarks, e.ended_at,
                   CASE WHEN e.decided_at IS NOT NULL
                        THEN ROUND(julianday(e.decided_at) - julianday(e.requested_at), 1) END AS days_to_decide
            FROM expedite_requests e
            JOIN approvals a ON a.id = e.approval_id
            JOIN projects p ON a.project_id = p.id
            WHERE 1 = 1{extra_on}
            ORDER BY e.id DESC
        """, fparams).fetchall()
        header = ['Approval Code', 'Project', 'Status', 'Reason', 'Requested By', 'Requester Role', 'Requested At',
                  'Needed By', 'Decided By', 'Decided At', 'Decision Remarks', 'Days to Decide', 'Expedite Ended']
        table = [[r['approval_code'], r['project_name'], r['status'], r['reason'], r['requested_by_name'], r['requested_by_role'],
                  reporting.fmt_stamp(r['requested_at']), reporting.fmt_day(r['requested_date']), r['decided_by_name'],
                  reporting.fmt_stamp(r['decided_at']), r['decision_remarks'],
                  r['days_to_decide'], reporting.fmt_stamp(r['ended_at'])] for r in rows]
        filename = f"Expedite_Requests_{curr_date}.csv"

    elif report_type == 'renewal_cycles':
        rows = cursor.execute(f"""
            SELECT r.renewal_code, a.approval_code, p.name AS project_name, auth.short_name AS authority, a.approval_type,
                   r.cycle_number, r.status, r.authority_reference_number, r.submission_date,
                   r.previous_validity_expiry_date, r.new_validity_expiry_date, r.decision_date, r.fee_amount
            FROM renewals r
            JOIN approvals a ON a.id = r.approval_id
            JOIN projects p ON a.project_id = p.id
            JOIN authorities auth ON a.authority_id = auth.id
            WHERE 1 = 1{extra_on}
            ORDER BY r.id DESC
        """, fparams).fetchall()
        header = ['Renewal Code', 'Approval Code', 'Project', 'Authority', 'Approval Type', 'Cycle', 'Status',
                  'Authority Reference', 'Submission Date', 'Previous Expiry', 'New Expiry', 'Decision Date', 'Fee (INR)']
        table = [[r['renewal_code'], r['approval_code'], r['project_name'], r['authority'], r['approval_type'], r['cycle_number'],
                  r['status'], r['authority_reference_number'], reporting.fmt_day(r['submission_date']),
                  reporting.fmt_day(r['previous_validity_expiry_date']), reporting.fmt_day(r['new_validity_expiry_date']),
                  reporting.fmt_day(r['decision_date']), r['fee_amount']] for r in rows]
        filename = f"Renewal_Cycles_{curr_date}.csv"

    else:
        # Default: All Approvals
        rows = cursor.execute(f"""
            SELECT 
                a.approval_code, p.code as project_code, p.name as project_name,
                auth.short_name as authority, a.approval_type, a.reference_number,
                a.submission_date, a.current_status, a.priority, a.assigned_to_name,
                a.expected_approval_date, a.official_deadline, a.validity_expiry_date,
                a.renewal_required, a.fee_amount, a.remarks
            FROM approvals a
            JOIN projects p ON a.project_id = p.id
            JOIN authorities auth ON a.authority_id = auth.id
            WHERE 1 = 1{extra_on}
            ORDER BY a.id ASC
        """, fparams).fetchall()
        header = [
            'Approval Code', 'Project Code', 'Project Name', 'Authority', 'Approval Type',
            'Reference Number', 'Submission Date', 'Current Status', 'Priority', 'Assigned To',
            'Expected Approval Date', 'Official Deadline', 'Validity Expiry Date', 'Renewal Required',
            'Govt Fee (INR)', 'Remarks'
        ]
        table = [[
            r['approval_code'], r['project_code'], r['project_name'], r['authority'],
            r['approval_type'], r['reference_number'], reporting.fmt_day(r['submission_date']), r['current_status'],
            r['priority'], r['assigned_to_name'], reporting.fmt_day(r['expected_approval_date']),
            reporting.fmt_day(r['official_deadline']), reporting.fmt_day(r['validity_expiry_date']),
            'Yes' if r['renewal_required'] else 'No', r['fee_amount'], r['remarks']
        ] for r in rows]
        filename = f"All_Statutory_Approvals_Master_{curr_date}.csv"

    filter_text = ', '.join(f'{k}={v}' for k, v in applied.items())
    audit.record(conn, 'REPORT_EXPORTED',
                 f"Exported the '{report_type}' report to CSV: {len(table)} row(s)" + (f" (filters: {filter_text})." if filter_text else '.'),
                 'REPORT', entity_type='report', entity_label=report_type)
    conn.commit()
    conn.close()

    return Response(
        reporting.csv_response_text(header, table),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment;filename={filename}"}
    )


# ============================================================================
# 8. USERS, AUTHORITIES & SETTINGS APIS
# ============================================================================

@app.route('/api/users', methods=['GET', 'POST'])
def manage_users():
    conn = get_db_connection()
    try:
        if request.method == 'GET':
            # Credential and lockout fields are never returned; a Legal Manager additionally sees the
            # sign-in name and account state (see accounts.list_users).
            return jsonify(accounts.list_users(conn))
        # POST (Legal Manager): add an employee, optionally with a sign-in and a one-time password.
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({'error': 'Send the user details as a JSON object.'}), 400
        return accounts.create_user(conn, data)
    finally:
        conn.close()


@app.route('/api/locations', methods=['GET'])
def list_locations():
    """Active locations the signed-in user is assigned to (other cities are never listed).

    Query: hubs=1 returns only the Hyderabad / Bangalore city hubs the user holds.
    """
    from locations import ensure_location_schema, list_city_hubs, list_locations as _list, user_location_ids
    conn = get_db_connection()
    try:
        ensure_location_schema(conn)
        mine = user_location_ids(conn, g.user['id'], apply_city=False)
        hubs_only = request.args.get('hubs', '').strip().lower() in ('1', 'true', 'yes')
        if hubs_only:
            hubs = [h for h in list_city_hubs(conn) if h['id'] in mine]
            return jsonify({'hubs': hubs, 'locations': hubs})
        return jsonify([loc for loc in _list(conn) if loc['id'] in mine])
    finally:
        conn.close()


@app.route('/api/users/<int:user_id>/locations', methods=['GET', 'PUT'])
def user_locations(user_id):
    """GET: locations assigned to a user. PUT (Legal Manager): replace the assignment list."""
    from locations import (
        assign_locations_as, attach_user_locations, ensure_location_schema,
        list_locations as _list_locations, user_location_ids,
    )
    conn = get_db_connection()
    try:
        ensure_location_schema(conn)
        user = conn.execute("SELECT id, name, role, active FROM users WHERE id = ?", (user_id,)).fetchone()
        if user is None:
            return jsonify({'error': 'User not found'}), 404
        if request.method == 'GET':
            # Non–Legal Managers may only read their own assignments.
            if g.user['role'] != 'Legal Manager' and g.user['id'] != user_id:
                return forbidden('You can only view your own location assignments.')
            body = {'id': user['id'], 'name': user['name'], 'role': user['role']}
            attach_user_locations(conn, body)
            mine = user_location_ids(conn, g.user['id'], apply_city=False)
            body['all_locations'] = [loc for loc in _list_locations(conn) if loc['id'] in mine]
            return jsonify(body)

        # PUT — Legal Manager only (ACCESS_RULES); replace assignments.
        data = request.get_json(silent=True) or {}
        raw = data.get('location_ids')
        if not isinstance(raw, list):
            return jsonify({'error': 'location_ids must be a list of location ids.'}), 400
        try:
            assign_locations_as(conn, g.user['id'], user_id, raw)
        except PermissionError as exc:
            return forbidden(str(exc))
        except ValueError as exc:
            return jsonify({'error': str(exc)}), 400
        audit.record(conn, 'USER_UPDATED', f"Updated location assignments for {user['name']}.",
                     'USER', entity_type='user', entity_id=user_id, entity_label=user['name'])
        conn.commit()
        body = {'id': user['id'], 'name': user['name'], 'role': user['role']}
        attach_user_locations(conn, body)
        return jsonify({
            'success': True,
            'user': body,
            'location_ids': list(user_location_ids(conn, user_id, user['role'], apply_city=False)),
        })
    finally:
        conn.close()


@app.route('/api/authorities', methods=['GET'])
def get_authorities():
    """Return the seven canonical authorities for dropdowns, filters and the directory.

    Legacy authority rows may still exist when historical approvals reference them; those
    are omitted from this list so they cannot be selected again. Pass include_legacy=1
    only for diagnostics — not used by the SPA.
    """
    from catalog import authority_logo_url, CANONICAL_AUTHORITY_CODES
    include_legacy = request.args.get('include_legacy') in ('1', 'true', 'yes')
    conn = get_db_connection()
    cursor = conn.cursor()
    rows = cursor.execute("""
        SELECT auth.*, COUNT(a.id) as approvals_count
        FROM authorities auth
        LEFT JOIN approvals a ON auth.id = a.authority_id
        GROUP BY auth.id
        ORDER BY auth.id ASC
    """).fetchall()
    conn.close()
    order = {code: idx for idx, code in enumerate(CANONICAL_AUTHORITY_CODES)}
    out = []
    for row in rows_to_list(rows):
        row['logo_url'] = authority_logo_url(row.get('code'))
        row['canonical'] = row.get('code') in CANONICAL_AUTHORITY_CODES
        if not include_legacy and not row['canonical']:
            continue
        out.append(row)
    # Stable catalog order (AAI … TSPCB) so every canonical authority, including TSPCB,
    # appears predictably in filters, create forms and the authority directory.
    out.sort(key=lambda r: order.get(r.get('code'), 999))
    return jsonify(out)


@app.route('/api/catalog/approvals', methods=['GET'])
def get_approval_catalog():
    """The seven official approval types and their issuing authorities."""
    from catalog import CANONICAL_APPROVALS, authority_logo_url
    items = [{
        'approval_type': label,
        'authority_code': code,
        'authority_name': name,
        'logo_url': authority_logo_url(code),
    } for label, code, name in CANONICAL_APPROVALS]
    return jsonify({'approvals': items})


def _notification_scope():
    """SQL fragment limiting notifications to those relevant to the current user.

    A notification addressed to a person (recipient_user_id, which is how every reminder from the
    daily check is stored) is visible only to that person. Older general notifications have no
    recipient: Legal Managers see those; a Legal Executive sees the ones about approvals assigned
    to them. Requires the approvals table to be joined as `a` and projects as `p` for location
    scoping (every role)."""
    me = g.user['id']
    if g.user['role'] == EXECUTIVE:
        scope = (" AND (n.recipient_user_id = ? OR (n.recipient_user_id IS NULL "
                 "AND (n.approval_id IS NULL OR a.assigned_to_id = ?)))")
        params = [me, me]
    elif g.user['role'] == 'Legal Manager':
        scope = " AND (n.recipient_user_id = ? OR n.recipient_user_id IS NULL)"
        params = [me]
    else:
        scope = " AND n.recipient_user_id = ?"
        params = [me]

    # Location (every role): only notifications tied to projects in the user's locations / city,
    # or notifications with no project at all (account / summary).
    from locations import ensure_location_schema, user_location_ids
    conn = get_db_connection()
    try:
        ensure_location_schema(conn)
        allowed = user_location_ids(conn, me, g.user['role'])
    finally:
        conn.close()
    if not allowed:
        scope += " AND p.id IS NULL"
    else:
        placeholders = ','.join('?' * len(allowed))
        scope += f" AND (p.id IS NULL OR p.location_id IN ({placeholders}))"
        params.extend(list(allowed))
    return scope, params


_CATEGORY_SQL = notification_category_sql('n')
# Read state is per person: read for them (notification_reads), flagged unread again by them
# (notification_unreads) or, failing both, as flagged in the original data (is_read).
_EFFECTIVE_READ_SQL = ("CASE WHEN r.notification_id IS NOT NULL THEN 1 WHEN uo.notification_id IS NOT NULL THEN 0 "
                       "WHEN n.is_read = 1 THEN 1 ELSE 0 END")
NOTIFICATION_CATEGORY_LABELS = {
    'DEADLINE': ('Due-date reminders', 'Reminders 30, 7 and 1 day before an approval is due, and when it is overdue.'),
    'RENEWAL': ('Renewal and expiry reminders', 'Renewal due dates and certificate validity expiry.'),
    'WORKFLOW': ('Workflow updates', 'Assignments, status changes, internal reviews, expedite requests and priority escalations.'),
    'SUMMARY': ('Daily compliance summary', 'One summary a day for Legal Managers.'),
    'ACCOUNT': ('Account and security', 'Role changes and locked accounts.'),
}
NOTIFICATION_TYPES = ('URGENT', 'WARNING', 'INFO', 'SUCCESS')


def _inbox_base():
    """FROM / WHERE for the signed-in user's inbox: what they may see (scope), without what they
    dismissed, and without the categories they switched off. Urgent alerts cannot be switched off."""
    scope_sql, scope_params = _notification_scope()
    me = g.user['id']
    sql = f"""
        FROM notifications n
        LEFT JOIN approvals a ON n.approval_id = a.id
        LEFT JOIN projects p ON p.id = COALESCE(n.project_id, a.project_id)
        LEFT JOIN notification_reads r ON r.notification_id = n.id AND r.user_id = ?
        LEFT JOIN notification_unreads uo ON uo.notification_id = n.id AND uo.user_id = ?
        LEFT JOIN notification_dismissals dis ON dis.notification_id = n.id AND dis.user_id = ?
        WHERE dis.notification_id IS NULL
          AND (n.type = 'URGENT' OR {_CATEGORY_SQL} NOT IN
               (SELECT category FROM notification_preferences WHERE user_id = ? AND enabled = 0))
          {scope_sql}"""
    return sql, [me, me, me, me] + scope_params


def _int_arg(name, default, minimum, maximum):
    raw = request.args.get(name)
    if raw in (None, ''):
        return default
    try:
        return max(minimum, min(maximum, int(raw)))
    except ValueError:
        return default


@app.route('/api/notifications', methods=['GET'])
def get_notifications():
    """The signed-in user's notifications, newest first.

    Optional filters: filter=unread, category=DEADLINE|RENEWAL|WORKFLOW|SUMMARY|ACCOUNT (or a
    comma-separated list of them), type=URGENT|WARNING|INFO|SUCCESS, q=<text>, and limit / offset
    for paging (default 50).
    `unread_count` always counts everything unread in the inbox, whatever the filters."""
    categories = [c.strip() for c in request.args.get('category', '').upper().split(',') if c.strip()]
    kind = request.args.get('type', '').strip().upper()
    for category in categories:
        if category not in NOTIFICATION_CATEGORIES:
            return jsonify({'error': f"Unknown category '{category}'."}), 400
    if kind and kind not in NOTIFICATION_TYPES:
        return jsonify({'error': f"Unknown type '{kind}'."}), 400
    only_unread = request.args.get('filter', '').strip().lower() == 'unread'
    text = request.args.get('q', '').strip()
    limit = _int_arg('limit', 50, 1, 200)
    offset = _int_arg('offset', 0, 0, 1000000)

    conn = get_db_connection()
    cursor = conn.cursor()
    base_sql, base_params = _inbox_base()
    where, params = '', []
    if categories:
        where += f" AND {_CATEGORY_SQL} IN ({','.join('?' * len(categories))})"
        params.extend(categories)
    if kind:
        where += " AND n.type = ?"
        params.append(kind)
    if only_unread:
        where += f" AND ({_EFFECTIVE_READ_SQL}) = 0"
    if text:
        like = '%' + text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        where += " AND (n.title LIKE ? ESCAPE '\\' OR n.message LIKE ? ESCAPE '\\' OR a.approval_code LIKE ? ESCAPE '\\')"
        params.extend([like] * 3)

    total = cursor.execute(f"SELECT COUNT(*) {base_sql} {where}", base_params + params).fetchone()[0]
    rows = cursor.execute(f"""
        SELECT n.id, n.title, n.message, n.type, n.approval_id, n.project_id, n.created_at,
               n.reminder_type, n.milestone, n.target_date, {_CATEGORY_SQL} AS category,
               {_EFFECTIVE_READ_SQL} AS is_read,
               a.approval_code, a.approval_type, a.current_status AS approval_status,
               p.name as project_name, p.code as project_code
        {base_sql} {where}
        ORDER BY n.created_at DESC, n.id DESC
        LIMIT ? OFFSET ?
    """, base_params + params + [limit, offset]).fetchall()

    unread_by_category = {c: 0 for c in NOTIFICATION_CATEGORIES}
    for r in cursor.execute(f"SELECT {_CATEGORY_SQL} AS category, COUNT(*) AS n {base_sql} "
                            f"AND ({_EFFECTIVE_READ_SQL}) = 0 GROUP BY category", base_params).fetchall():
        unread_by_category[r['category']] = r['n']
    unread_count = sum(unread_by_category.values())

    last_check = None
    if g.user['role'] == 'Legal Manager':
        run = cursor.execute("""
            SELECT run_date, started_at, trigger_source, created_count, skipped_duplicates
            FROM notification_runs ORDER BY id DESC LIMIT 1
        """).fetchone()
        last_check = dict(run) if run else None
    conn.close()
    return jsonify({'notifications': rows_to_list(rows), 'unread_count': unread_count, 'last_check': last_check,
                    'total': total, 'limit': limit, 'offset': offset, 'has_more': offset + len(rows) < total,
                    'unread_by_category': unread_by_category})


@app.route('/api/notifications/run-check', methods=['POST'])
def run_notification_check_now():
    """Run today's reminder check immediately (the same check the scheduler runs every day).
    Safe to repeat: reminders that already exist are not created again. Only counts are
    returned, never other people's notifications."""
    conn = get_db_connection()
    try:
        # Automatic expiry and priority escalation first, so the reminders reflect them.
        maintenance = workflow.run_maintenance(conn, app_today(), force=True)
        result = run_notification_check(conn, trigger=f"manual ({g.user['name']})")
    finally:
        conn.close()
    return jsonify({'success': True, 'run_date': result['run_date'],
                    'created': result['created'], 'duplicates': result['duplicates'],
                    'expired': maintenance['expired'], 'priority_changed': maintenance['priority_changed']})


def _visible_notification(cursor, notif_id):
    scope_sql, scope_params = _notification_scope()
    return cursor.execute(f"""
        SELECT n.id, n.is_read
        FROM notifications n
        LEFT JOIN approvals a ON n.approval_id = a.id
        LEFT JOIN projects p ON p.id = COALESCE(n.project_id, a.project_id)
        WHERE n.id = ? {scope_sql}
    """, [notif_id] + scope_params).fetchone()


@app.route('/api/notifications/<int:notif_id>/read', methods=['PATCH'])
def mark_notification_read(notif_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    if not _visible_notification(cursor, notif_id):
        conn.close()
        return jsonify({'error': 'Notification not found'}), 404
    cursor.execute("INSERT OR IGNORE INTO notification_reads (user_id, notification_id) VALUES (?, ?)",
                   (g.user['id'], notif_id))
    cursor.execute("DELETE FROM notification_unreads WHERE user_id = ? AND notification_id = ?", (g.user['id'], notif_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/api/notifications/<int:notif_id>/unread', methods=['PATCH'])
def mark_notification_unread(notif_id):
    """Flag a notification unread again, for this user only."""
    conn = get_db_connection()
    cursor = conn.cursor()
    row = _visible_notification(cursor, notif_id)
    if not row:
        conn.close()
        return jsonify({'error': 'Notification not found'}), 404
    cursor.execute("DELETE FROM notification_reads WHERE user_id = ? AND notification_id = ?", (g.user['id'], notif_id))
    if row['is_read'] == 1:   # flagged read for everyone in the original data: override it for this user
        cursor.execute("INSERT OR IGNORE INTO notification_unreads (user_id, notification_id) VALUES (?, ?)",
                       (g.user['id'], notif_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/api/notifications/<int:notif_id>', methods=['DELETE'])
def dismiss_notification(notif_id):
    """Remove a notification from this user's inbox. Other people's inboxes and the stored
    notification (which de-duplication relies on) are not affected."""
    conn = get_db_connection()
    cursor = conn.cursor()
    if not _visible_notification(cursor, notif_id):
        conn.close()
        return jsonify({'error': 'Notification not found'}), 404
    cursor.execute("INSERT OR IGNORE INTO notification_dismissals (user_id, notification_id) VALUES (?, ?)",
                   (g.user['id'], notif_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/api/notifications/clear-read', methods=['POST'])
def clear_read_notifications():
    """Dismiss every notification this user has already read."""
    conn = get_db_connection()
    cursor = conn.cursor()
    base_sql, base_params = _inbox_base()
    cur = cursor.execute(f"""
        INSERT OR IGNORE INTO notification_dismissals (user_id, notification_id)
        SELECT ?, n.id {base_sql} AND ({_EFFECTIVE_READ_SQL}) = 1
    """, [g.user['id']] + base_params)
    cleared = cur.rowcount
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'cleared': cleared})


@app.route('/api/notifications/mark-all-read', methods=['POST'])
def mark_all_notifications_read():
    conn = get_db_connection()
    cursor = conn.cursor()
    # Marks only the notifications this user can see, and only for this user.
    base_sql, base_params = _inbox_base()
    cursor.execute(f"""
        INSERT OR IGNORE INTO notification_reads (user_id, notification_id)
        SELECT ?, n.id {base_sql} AND ({_EFFECTIVE_READ_SQL}) = 0
    """, [g.user['id']] + base_params)
    cursor.execute("DELETE FROM notification_unreads WHERE user_id = ?", (g.user['id'],))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/api/notifications/preferences', methods=['GET', 'PUT'])
def notification_preferences():
    """Which kinds of notification this user wants to see. A switched-off kind is hidden from the
    bell and the unread count, never deleted (switch it on again to see it), and urgent alerts
    are always shown."""
    conn = get_db_connection()
    cursor = conn.cursor()
    me = g.user['id']
    if request.method == 'PUT':
        data = request.get_json(silent=True)
        prefs = data.get('preferences') if isinstance(data, dict) else None
        if not isinstance(prefs, dict) or not prefs:
            conn.close()
            return jsonify({'error': "Send {'preferences': {CATEGORY: true|false}}."}), 400
        for category, enabled in prefs.items():
            if category not in NOTIFICATION_CATEGORIES or not isinstance(enabled, bool):
                conn.close()
                return jsonify({'error': f"Invalid preference '{category}'. Use one of {list(NOTIFICATION_CATEGORIES)} with true or false."}), 400
        for category, enabled in prefs.items():
            cursor.execute("""INSERT INTO notification_preferences (user_id, category, enabled) VALUES (?, ?, ?)
                              ON CONFLICT(user_id, category) DO UPDATE SET enabled = excluded.enabled,
                              updated_at = CURRENT_TIMESTAMP""", (me, category, 1 if enabled else 0))
        conn.commit()
    stored = {r['category']: r['enabled'] for r in cursor.execute(
        "SELECT category, enabled FROM notification_preferences WHERE user_id = ?", (me,))}
    conn.close()
    return jsonify({
        'preferences': [{'category': c, 'label': NOTIFICATION_CATEGORY_LABELS[c][0],
                         'description': NOTIFICATION_CATEGORY_LABELS[c][1], 'enabled': stored.get(c, 1) == 1}
                        for c in NOTIFICATION_CATEGORIES],
        'note': 'Urgent alerts (overdue and expired) are always shown.',
    })


# ============================================================================
# 9. MAIN WEB SHELL ROUTE
# ============================================================================

@app.route('/')
@app.route('/login')
def index():
    """Serves the single-page application shell. The page itself holds no data: it shows the
    login screen until /api/auth/me confirms a session, and every /api/ call is authenticated."""
    return render_template('index.html')


if __name__ == '__main__':
    print(f'Database: {_DATABASE_PATH}')
    print(f'Uploads:  {_UPLOAD_FOLDER}')
    init_db()
    # The Flask reloader runs this file twice (a watcher process and the real server); the daily
    # reminder scheduler must live only in the process that serves requests.
    if os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        start_scheduler()
    # Runs locally on port 5000
    app.run(host='127.0.0.1', port=5000, debug=True)
