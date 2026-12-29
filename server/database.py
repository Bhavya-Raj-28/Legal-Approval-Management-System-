"""
Database configuration and schema management for Legal Approval Management System.
Uses SQLite for robust local transactional persistence.
"""
import sqlite3
import os
from datetime import datetime

def project_root():
    """Repository root (parent of server/)."""
    return os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def legacy_db_path():
    """Path of the existing application database at the project root. Never a seed or test target."""
    return os.path.abspath(os.path.join(project_root(), 'legal_approvals.db'))

# Backward-compatible name for the original database file. Live connections use get_db_path().
DB_PATH = legacy_db_path()

def development_data_dir():
    """Dedicated development-data directory outside OneDrive / the project tree.

    Windows: %LOCALAPPDATA%\\CSCD\\dev-data
    Linux/macOS: $XDG_DATA_HOME/cscd/dev-data or ~/.local/share/cscd/dev-data
    """
    local_app_data = os.environ.get('LOCALAPPDATA')
    if local_app_data:
        return os.path.abspath(os.path.join(local_app_data, 'CSCD', 'dev-data'))
    xdg = (os.environ.get('XDG_DATA_HOME') or '').strip()
    if xdg:
        return os.path.abspath(os.path.join(xdg, 'cscd', 'dev-data'))
    return os.path.abspath(os.path.join(os.path.expanduser('~'), '.local', 'share', 'cscd', 'dev-data'))


def development_db_path():
    """Empty development database, separate from the existing legal_approvals.db file."""
    return os.path.join(development_data_dir(), 'legal_approvals.db')


def production_data_dir():
    """Recommended persistent data root for Linux production (override with CSCD_DATA_DIR).

    Never used as a silent default for the database or uploads — CSCD_DATABASE_PATH and
    CSCD_UPLOAD_FOLDER must still be set explicitly. Never points at the project-root
    legal_approvals.db.
    """
    configured = (os.environ.get('CSCD_DATA_DIR') or '').strip().strip('"')
    if configured:
        return os.path.abspath(configured)
    return '/var/lib/cscd'


def production_db_path():
    return os.path.join(production_data_dir(), 'legal_approvals.db')


def production_upload_folder():
    return os.path.join(production_data_dir(), 'uploads')

class ConfigurationError(RuntimeError):
    """Raised when the database or upload location has not been configured explicitly."""

def _env_path(name):
    return os.environ.get(name, '').strip().strip('"')

def get_db_path():
    """Resolve the database path when a connection is opened.

    CSCD_DATABASE_PATH must select the database explicitly. There is no default:
    if it is unset, nothing is opened, and in particular the existing
    legal_approvals.db next to this module is never used implicitly.
    """
    configured = _env_path('CSCD_DATABASE_PATH')
    if not configured:
        raise ConfigurationError(
            'CSCD_DATABASE_PATH is not set. The database location must be configured explicitly; '
            'there is no default. For development use '
            f'{development_db_path()}. For Linux production use '
            f'{production_db_path()} (never the project-root legal_approvals.db).'
        )
    return os.path.abspath(configured)

def get_upload_folder():
    """Resolve the uploads folder. CSCD_UPLOAD_FOLDER must be set explicitly; there is no default."""
    configured = _env_path('CSCD_UPLOAD_FOLDER')
    if not configured:
        raise ConfigurationError(
            'CSCD_UPLOAD_FOLDER is not set. The uploads location must be configured explicitly; '
            'there is no default. For development use '
            f'{os.path.join(development_data_dir(), "uploads")}. For Linux production use '
            f'{production_upload_folder()}.'
        )
    return os.path.abspath(configured)

def _normalize_path(path):
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))

def _is_inside(path, directory):
    candidate = _normalize_path(path)
    root = _normalize_path(directory)
    try:
        return os.path.commonpath([candidate, root]) == root
    except ValueError:
        return False

def protected_database_reason(path):
    """Return why a path must not be seeded or used as a disposable test database."""
    candidate = _normalize_path(path)
    if candidate == _normalize_path(legacy_db_path()):
        return f'{path} is the existing legal_approvals.db file and must not be modified by seed or tests.'
    if 'onedrive' in candidate:
        return f'{path} is inside OneDrive and must not be used as a seed or test database.'
    return None

def assert_seed_allowed():
    """Seeding is off unless it is explicitly enabled and aimed at the development database."""
    if os.environ.get('CSCD_ALLOW_SEED') != 'yes':
        raise SystemExit('Refusing to seed: set CSCD_ALLOW_SEED=yes to enable seeding. No database was opened.')
    raw = os.environ.get('CSCD_DATABASE_PATH', '').strip().strip('"')
    if not raw:
        raise SystemExit('Refusing to seed: CSCD_DATABASE_PATH is not set. Seeding never uses the existing legal_approvals.db by default.')
    target = os.path.abspath(raw)
    reason = protected_database_reason(target)
    if reason:
        raise SystemExit(f'Refusing to seed: {reason}')
    if not _is_inside(target, development_data_dir()):
        raise SystemExit(
            'Refusing to seed: CSCD_DATABASE_PATH must be inside the dedicated development-data directory '
            f'({development_data_dir()}).'
        )
    return target

def get_db_connection(db_path=None):
    """Returns a SQLite connection with Row row_factory for dict-like access.

    Uses a busy timeout and WAL so a long SMTP / reminder run does not make
    interactive requests (login, dashboard) fail with "database is locked".
    """
    path = os.path.abspath(db_path) if db_path else get_db_path()
    # Wait up to 30s for a lock instead of failing immediately (default is 5s).
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    except sqlite3.Error:
        # Some locked / read-only volumes reject WAL; continue with the default journal.
        pass
    return conn

# Authentication columns added to the users table (see ensure_auth_schema).
AUTH_USER_COLUMNS = {
    'username': 'TEXT',
    'password_hash': 'TEXT',
    'failed_login_attempts': 'INTEGER NOT NULL DEFAULT 0',
    'locked_until': 'TEXT',
    'last_login_at': 'TEXT',
}

def ensure_auth_schema(conn):
    """Adds the authentication columns and tables. Idempotent and additive: no existing
    column, row or table is changed or removed."""
    cursor = conn.cursor()
    existing = {row[1] for row in cursor.execute("PRAGMA table_info(users)")}
    for column, definition in AUTH_USER_COLUMNS.items():
        if column not in existing:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
    # Usernames are unique ignoring case; accounts without a username (no login) are exempt.
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username
        ON users(username COLLATE NOCASE) WHERE username IS NOT NULL
    """)
    # Server-side login sessions. Only a SHA-256 hash of the session token is stored.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS auth_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        token_hash TEXT UNIQUE NOT NULL,
        user_id INTEGER NOT NULL,
        csrf_token TEXT NOT NULL,
        created_at TEXT NOT NULL,
        last_seen_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    """)
    # Read state is kept per user, so one person marking alerts as read does not clear them for others.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS notification_reads (
        user_id INTEGER NOT NULL,
        notification_id INTEGER NOT NULL,
        read_at TEXT DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, notification_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (notification_id) REFERENCES notifications(id) ON DELETE CASCADE
    );
    """)
    ensure_two_role_model(conn)


def ensure_two_role_model(conn):
    """Retire Admin and Management: migrate rows and reject those roles on write.

    Existing Admin accounts become Legal Manager; Management becomes Legal Executive.
    Triggers enforce the two-role model even when an older CHECK constraint still lists
    the retired names (SQLite cannot ALTER CHECK in place).
    """
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET role = 'Legal Manager' WHERE role = 'Admin'")
    cursor.execute("UPDATE users SET role = 'Legal Executive' WHERE role = 'Management'")
    cursor.execute("DROP TRIGGER IF EXISTS trg_users_role_insert")
    cursor.execute("DROP TRIGGER IF EXISTS trg_users_role_update")
    cursor.execute("""
    CREATE TRIGGER trg_users_role_insert
    BEFORE INSERT ON users
    BEGIN
        SELECT CASE
            WHEN NEW.role NOT IN ('Legal Manager', 'Legal Executive')
            THEN RAISE(ABORT, 'Role must be Legal Manager or Legal Executive.')
        END;
    END;
    """)
    cursor.execute("""
    CREATE TRIGGER trg_users_role_update
    BEFORE UPDATE OF role ON users
    BEGIN
        SELECT CASE
            WHEN NEW.role NOT IN ('Legal Manager', 'Legal Executive')
            THEN RAISE(ABORT, 'Role must be Legal Manager or Legal Executive.')
        END;
    END;
    """)

# Columns added to the existing notifications table for targeted, de-duplicated reminders.
# Rows created before this change leave them all NULL and keep behaving as before.
NOTIFICATION_COLUMNS = {
    'recipient_user_id': 'INTEGER REFERENCES users(id) ON DELETE CASCADE',  # NULL = general notification
    'reminder_type': 'TEXT',   # DUE_DATE, RENEWAL_DUE, VALIDITY_EXPIRY or SUMMARY
    'milestone': 'TEXT',       # 30_DAYS, 7_DAYS, 1_DAY, PASSED (SUMMARY: the run date)
    'target_date': 'TEXT',     # the due / renewal / expiry date being reminded about
    'dedupe_key': 'TEXT',      # reminder_type:milestone:target_date (per recipient and approval)
}

def ensure_notification_schema(conn):
    """Adds the reminder columns, the de-duplication index and the run log. Idempotent and
    additive: no existing column, row or table is changed or removed."""
    cursor = conn.cursor()
    existing = {row[1] for row in cursor.execute("PRAGMA table_info(notifications)")}
    for column, definition in NOTIFICATION_COLUMNS.items():
        if column not in existing:
            cursor.execute(f"ALTER TABLE notifications ADD COLUMN {column} {definition}")
    # One reminder per recipient, approval, reminder type, milestone and target date. The
    # database enforces it, so concurrent runs (scheduler, CLI, manual trigger) cannot duplicate.
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_notifications_dedupe
        ON notifications(recipient_user_id, COALESCE(approval_id, 0), dedupe_key)
        WHERE dedupe_key IS NOT NULL
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_notifications_recipient
        ON notifications(recipient_user_id, created_at)
    """)
    # One row per daily check, so it is visible when the check last ran and what it produced.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS notification_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_date TEXT NOT NULL,
        started_at TEXT NOT NULL,
        trigger_source TEXT NOT NULL,
        created_count INTEGER NOT NULL DEFAULT 0,
        skipped_duplicates INTEGER NOT NULL DEFAULT 0
    );
    """)

# Columns added to the existing approvals table for priority escalation, expedite and sign-off time.
# Existing rows keep their values: the new columns are NULL (or 0) until the workflow touches them.
APPROVAL_WORKFLOW_COLUMNS = {
    'base_priority': 'TEXT',              # the priority a person chose; escalation never lowers it
    'priority_reason': 'TEXT',            # why the stored priority is higher than base_priority (NULL = not escalated)
    'priority_escalated_at': 'TEXT',      # when the current automatic escalation was applied (UTC)
    'expedited': 'INTEGER NOT NULL DEFAULT 0',   # 1 once an expedite request has been approved
    'expedited_at': 'TEXT',
    'internal_review_at': 'TEXT',         # when the latest internal review decision was recorded (UTC)
    # How far before validity expiry the authority expects renewal preparation to start.
    # Used to recommend renewal_due_date; the due date itself stays editable.
    'authority_lead_period': 'INTEGER',
    'authority_lead_unit': "TEXT NOT NULL DEFAULT 'days'",
    # Set when the approval is marked Approved (start of renewal tracking).
    'certificate_issue_date': 'TEXT',
    # 1 when the approval type is user-defined (not one of the seven catalog approvals).
    'is_custom': 'INTEGER NOT NULL DEFAULT 0',
}
EXPEDITE_HISTORY_COLUMNS = {
    'previous_base_priority': 'TEXT',     # the chosen priority before the expedite; restored when the case closes
    'ended_at': 'TEXT',                   # when the expedite stopped being active (the approval closed)
    'ended_reason': 'TEXT',
}
RENEWAL_ACTIVE_STATUSES = ('Initiated', 'Submitted', 'Under Review', 'Clarification Required')
RENEWAL_ALL_STATUSES = RENEWAL_ACTIVE_STATUSES + ('Approved', 'Rejected', 'Cancelled')


def _add_missing_columns(cursor, table, columns):
    existing = {row[1] for row in cursor.execute(f"PRAGMA table_info({table})")}
    for column, definition in columns.items():
        if column not in existing:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _ensure_priority_manual(conn):
    """priority_manual = 1 when a person chose the priority; 0 (the default) lets the dates decide.
    Added once: approvals whose priority someone explicitly changed keep that choice, every other
    approval is handed to the dates and recalculated straight away."""
    existing = {row[1] for row in conn.execute("PRAGMA table_info(approvals)")}
    if 'priority_manual' in existing:
        return
    conn.execute("ALTER TABLE approvals ADD COLUMN priority_manual INTEGER NOT NULL DEFAULT 0")
    conn.execute("""
        UPDATE approvals SET priority_manual = 1
        WHERE id IN (SELECT approval_id FROM activity_logs
                     WHERE action_type = 'PRIORITY_CHANGED' AND approval_id IS NOT NULL)
    """)
    import workflow
    from notifications import app_today
    today = app_today()
    filed = workflow.renewal_filed_ids(conn)
    for row in conn.execute("SELECT * FROM approvals").fetchall():
        workflow._apply_priority(conn, row, today, row['id'] in filed, notify=False, log=False)


def ensure_workflow_schema(conn):
    """Adds what the approval workflow needs: the review history, expedite requests, renewals,
    regulatory date tracking columns and a small state table. Idempotent and additive: no
    existing column, row or table is changed or removed."""
    cursor = conn.cursor()
    _add_missing_columns(cursor, 'approvals', APPROVAL_WORKFLOW_COLUMNS)

    # Every internal review decision, kept as history (the approvals row only holds the latest).
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS approval_reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        approval_id INTEGER NOT NULL,
        review_status TEXT NOT NULL,
        comments TEXT,
        reviewer_id INTEGER,
        reviewer_name TEXT NOT NULL,
        reviewer_role TEXT NOT NULL,
        reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE CASCADE
    );
    """)

    # Requests to expedite a case. A decision (approve / reject / cancel) is recorded on the row.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS expedite_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        approval_id INTEGER NOT NULL,
        requested_by_id INTEGER,
        requested_by_name TEXT NOT NULL,
        requested_by_role TEXT NOT NULL,
        reason TEXT NOT NULL,
        requested_date TEXT,
        requested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending', 'Approved', 'Rejected', 'Cancelled')),
        decided_by_id INTEGER,
        decided_by_name TEXT,
        decided_by_role TEXT,
        decided_at TEXT,
        decision_remarks TEXT,
        previous_priority TEXT,
        resulting_priority TEXT,
        FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE CASCADE
    );
    """)
    # When an expedited approval closes, the expedite ends but the request row is kept as history:
    # these columns record when and why it ended and the priority it is returned to.
    _add_missing_columns(cursor, 'expedite_requests', EXPEDITE_HISTORY_COLUMNS)
    # At most one undecided request per approval, enforced by the database.
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_expedite_one_pending
        ON expedite_requests(approval_id) WHERE status = 'Pending'
    """)

    # One row per renewal attempt (cycle) of an approval's certificate. The original approval
    # and its documents stay as they are; a renewal only changes the approval's validity dates
    # when the authority approves it, and the dates it replaced are kept on the renewal row.
    active = ", ".join(f"'{s}'" for s in RENEWAL_ACTIVE_STATUSES)
    statuses = ", ".join(f"'{s}'" for s in RENEWAL_ALL_STATUSES)
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS renewals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        renewal_code TEXT UNIQUE NOT NULL,
        approval_id INTEGER NOT NULL,
        cycle_number INTEGER NOT NULL DEFAULT 1,
        status TEXT NOT NULL DEFAULT 'Initiated' CHECK(status IN ({statuses})),
        renewal_application_date TEXT,
        submission_date TEXT,
        authority_reference_number TEXT,
        previous_validity_expiry_date TEXT,
        previous_renewal_due_date TEXT,
        new_validity_expiry_date TEXT,
        new_renewal_due_date TEXT,
        decision_date TEXT,
        fee_amount REAL DEFAULT 0.0,
        challan_number TEXT,
        remarks TEXT,
        initiated_by_id INTEGER,
        initiated_by_name TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        completed_at TEXT,
        FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE CASCADE
    );
    """)
    cursor.execute(f"""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_renewals_one_active
        ON renewals(approval_id) WHERE status IN ({active})
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_renewals_approval ON renewals(approval_id)")

    # Documents attached to a renewal (NULL for every document that existed before).
    _add_missing_columns(cursor, 'documents', {'renewal_id': 'INTEGER REFERENCES renewals(id) ON DELETE SET NULL'})

    # Regulatory date tracking: which date was set, the value it replaced, and who entered it.
    _add_missing_columns(cursor, 'verified_deadlines', {
        'date_type': "TEXT NOT NULL DEFAULT 'official_deadline'",
        'previous_date': 'TEXT',
        'entered_by_id': 'INTEGER',
        'source_document_id': 'INTEGER',
    })

    # Small key/value state, e.g. the date the daily maintenance last ran.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS system_state (
        key TEXT PRIMARY KEY,
        value TEXT
    );
    """)
    _ensure_priority_manual(conn)


# ----------------------------------------------------------------------------
# User management, notification preferences and the audit history
# ----------------------------------------------------------------------------
ACCOUNT_USER_COLUMNS = {
    'must_change_password': 'INTEGER NOT NULL DEFAULT 0',   # 1 after an administrator set or reset the password
    'password_changed_at': 'TEXT',
    'deactivated_at': 'TEXT',
    'updated_at': 'TEXT',
    # Self-registered accounts start at 0 until the Gmail verification code is entered.
    'email_verified': 'INTEGER NOT NULL DEFAULT 1',
    # Self-registered accounts start at 0 and finish the onboarding pages after first sign-in.
    'onboarding_completed': 'INTEGER NOT NULL DEFAULT 1',
}

NOTIFICATION_CATEGORIES = ('DEADLINE', 'RENEWAL', 'WORKFLOW', 'SUMMARY', 'ACCOUNT')


def notification_category_sql(alias='n'):
    """SQL expression that sorts a notification into one of NOTIFICATION_CATEGORIES. Reminders
    carry a reminder_type; the older assignment / status notifications have none (WORKFLOW)."""
    return (f"CASE WHEN {alias}.reminder_type = 'DUE_DATE' THEN 'DEADLINE' "
            f"WHEN {alias}.reminder_type IN ('RENEWAL_DUE', 'VALIDITY_EXPIRY') THEN 'RENEWAL' "
            f"WHEN {alias}.reminder_type = 'SUMMARY' THEN 'SUMMARY' "
            f"WHEN {alias}.reminder_type = 'ACCOUNT' THEN 'ACCOUNT' "
            f"ELSE 'WORKFLOW' END")


def ensure_account_schema(conn):
    """Columns for user management and the per-user notification state (dismissed, marked unread,
    preferences). Idempotent and additive."""
    cursor = conn.cursor()
    _add_missing_columns(cursor, 'users', ACCOUNT_USER_COLUMNS)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS notification_dismissals (
        user_id INTEGER NOT NULL,
        notification_id INTEGER NOT NULL,
        dismissed_at TEXT DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, notification_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (notification_id) REFERENCES notifications(id) ON DELETE CASCADE
    );
    """)
    # "Marked unread" overrides a notification that the original data flagged as read for everyone.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS notification_unreads (
        user_id INTEGER NOT NULL,
        notification_id INTEGER NOT NULL,
        PRIMARY KEY (user_id, notification_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (notification_id) REFERENCES notifications(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS notification_preferences (
        user_id INTEGER NOT NULL,
        category TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, category),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    """)
    # One-time codes for Gmail verification during self-registration.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS email_verifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        code_hash TEXT NOT NULL,
        purpose TEXT NOT NULL DEFAULT 'register',
        attempts INTEGER NOT NULL DEFAULT 0,
        expires_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        consumed_at TEXT,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_verifications_user ON email_verifications(user_id, purpose)")
    from assignees import ensure_assignee_schema
    ensure_assignee_schema(conn)
    from catalog import (
        ensure_catalog_authorities,
        rename_legacy_approval_types,
        repair_authority_mappings,
        retire_non_canonical_authorities,
    )
    ensure_catalog_authorities(conn)
    rename_legacy_approval_types(conn)
    repair_authority_mappings(conn)
    retire_non_canonical_authorities(conn)
    from locations import ensure_location_schema
    ensure_location_schema(conn)
    # Reminder emails already sent (or failed) for a person / approval / milestone / date.
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS email_dispatches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        recipient_user_id INTEGER NOT NULL,
        recipient_email TEXT NOT NULL,
        recipient_role TEXT NOT NULL,
        approval_id INTEGER NOT NULL,
        reminder_type TEXT NOT NULL,
        milestone TEXT NOT NULL,
        target_date TEXT NOT NULL,
        subject TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('sent', 'failed', 'skipped')),
        error TEXT,
        sent_at TEXT NOT NULL,
        UNIQUE (recipient_user_id, approval_id, reminder_type, milestone, target_date),
        FOREIGN KEY (recipient_user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE CASCADE
    );
    """)


def _audit_from_activity(p):
    """The audit_events column values for an activity_logs row, as SQL expressions. `p` is the
    row prefix: 'NEW.' inside the trigger, 'l.' when copying existing rows."""
    return {
        'occurred_at': f"COALESCE({p}created_at, CURRENT_TIMESTAMP)",
        # An actor is only linked to a user when the name identifies exactly one account.
        'actor_user_id': (f"CASE WHEN (SELECT COUNT(*) FROM users WHERE name = {p}user_name) = 1 "
                          f"THEN (SELECT id FROM users WHERE name = {p}user_name) END"),
        'actor_name': f"{p}user_name",
        'actor_role': f"{p}user_role",
        'action_type': f"{p}action_type",
        'category': (f"CASE WHEN {p}action_type LIKE 'DOCUMENT%' THEN 'DOCUMENT' "
                     f"WHEN {p}approval_id IS NULL AND {p}project_id IS NOT NULL THEN 'PROJECT' "
                     f"ELSE 'APPROVAL' END"),
        'entity_type': (f"CASE WHEN {p}approval_id IS NOT NULL THEN 'approval' "
                        f"WHEN {p}project_id IS NOT NULL THEN 'project' ELSE 'system' END"),
        'entity_id': f"COALESCE({p}approval_id, {p}project_id)",
        'entity_label': (f"COALESCE((SELECT approval_code FROM approvals WHERE id = {p}approval_id), "
                         f"(SELECT name FROM projects WHERE id = {p}project_id))"),
        'approval_id': f"{p}approval_id",
        'project_id': f"{p}project_id",
        'approval_code': f"(SELECT approval_code FROM approvals WHERE id = {p}approval_id)",
        'project_name': f"(SELECT name FROM projects WHERE id = {p}project_id)",
        'summary': f"{p}details",
        'old_value': f"{p}old_value",
        'new_value': f"{p}new_value",
        'source': "'activity'",
        'source_activity_id': f"{p}id",
    }


def ensure_audit_schema(conn):
    """The audit history: one append-only table that every recorded event ends up in.

    * Approval, project and document events written to activity_logs are copied by a trigger, so
      every existing and future write path is covered, and the copy keeps the approval code and
      project name as they were (an approval or project that is deleted later still reads
      correctly, whereas its activity_logs rows disappear with it).
    * Everything else (sign-in, user management, exports, deletions, document downloads) is
      written by audit.record().
    * Triggers refuse any UPDATE or DELETE, so history cannot be edited or removed through the
      application or by accident.
    Idempotent and additive; rows that already exist in activity_logs are copied once."""
    cursor = conn.cursor()
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS audit_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        occurred_at TEXT NOT NULL,
        actor_user_id INTEGER,
        actor_name TEXT NOT NULL,
        actor_role TEXT,
        action_type TEXT NOT NULL,
        category TEXT NOT NULL,
        entity_type TEXT,
        entity_id INTEGER,
        entity_label TEXT,
        approval_id INTEGER,
        project_id INTEGER,
        approval_code TEXT,
        project_name TEXT,
        summary TEXT NOT NULL,
        old_value TEXT,
        new_value TEXT,
        ip_address TEXT,
        source TEXT NOT NULL DEFAULT 'app',
        source_activity_id INTEGER
    );
    """)
    for name, columns in (
        ('idx_audit_time', 'occurred_at'),
        ('idx_audit_category', 'category, occurred_at'),
        ('idx_audit_actor', 'actor_user_id, occurred_at'),
        ('idx_audit_approval', 'approval_id'),
        ('idx_audit_project', 'project_id'),
        ('idx_audit_action', 'action_type'),
    ):
        cursor.execute(f"CREATE INDEX IF NOT EXISTS {name} ON audit_events({columns})")

    new_row = _audit_from_activity('NEW.')
    columns = ', '.join(new_row)
    cursor.execute(f"""
    CREATE TRIGGER IF NOT EXISTS trg_activity_to_audit AFTER INSERT ON activity_logs
    BEGIN
        INSERT INTO audit_events ({columns}) SELECT {', '.join(new_row.values())};
    END;
    """)
    cursor.execute("""
    CREATE TRIGGER IF NOT EXISTS trg_audit_no_update BEFORE UPDATE ON audit_events
    BEGIN
        SELECT RAISE(ABORT, 'Audit history cannot be changed.');
    END;
    """)
    cursor.execute("""
    CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete BEFORE DELETE ON audit_events
    BEGIN
        SELECT RAISE(ABORT, 'Audit history cannot be deleted.');
    END;
    """)

    # One-time copy of the activity that was recorded before the audit history existed.
    done = cursor.execute("SELECT 1 FROM system_state WHERE key = 'audit_backfilled'").fetchone()
    if not done:
        old_row = _audit_from_activity('l.')
        cursor.execute(f"""
            INSERT INTO audit_events ({columns})
            SELECT {', '.join(old_row.values())} FROM activity_logs l ORDER BY l.id
        """)
        cursor.execute("INSERT OR REPLACE INTO system_state (key, value) VALUES ('audit_backfilled', 'yes')")


def reset_audit_for_reseed(conn):
    """Empty the audit history. Only the sample-data loader calls this (it refuses the original
    and OneDrive databases), because loading the sample data replaces everything it recorded."""
    cursor = conn.cursor()
    cursor.execute("DROP TRIGGER IF EXISTS trg_audit_no_delete")
    cursor.execute("DELETE FROM audit_events")
    cursor.execute("DELETE FROM sqlite_sequence WHERE name = 'audit_events'")
    cursor.execute("""
    CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete BEFORE DELETE ON audit_events
    BEGIN
        SELECT RAISE(ABORT, 'Audit history cannot be deleted.');
    END;
    """)


def init_db(db_path=None):
    """Initializes database schema if tables do not exist, and applies the additive
    authentication migration. Refuses the existing legal_approvals.db and OneDrive paths,
    because this function writes to the database it is given."""
    target = os.path.abspath(db_path) if db_path else get_db_path()
    reason = protected_database_reason(target)
    if reason:
        raise RuntimeError(f'Refusing to initialize or migrate the database: {reason}')
    conn = get_db_connection(target)
    cursor = conn.cursor()

    # Users Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('Legal Manager', 'Legal Executive')),
        department TEXT DEFAULT 'Legal & Regulatory Compliance',
        avatar TEXT,
        phone TEXT,
        active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # Projects Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        location TEXT NOT NULL,
        project_manager TEXT NOT NULL,
        start_date TEXT NOT NULL,
        estimated_completion TEXT,
        status TEXT NOT NULL CHECK(status IN ('Planning', 'Statutory Clearance', 'Under Construction', 'Finishing Stage', 'Handover')),
        rera_number TEXT,
        project_type TEXT DEFAULT 'Residential High-Rise',
        total_builtup_area TEXT,
        description TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # Authorities Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS authorities (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        short_name TEXT NOT NULL,
        description TEXT,
        jurisdiction TEXT,
        portal_name TEXT,
        contact_email TEXT,
        contact_phone TEXT,
        address TEXT
    );
    """)

    # Approvals Table (Core Statutory Approval Management)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS approvals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        approval_code TEXT UNIQUE NOT NULL,
        project_id INTEGER NOT NULL,
        authority_id INTEGER NOT NULL,
        approval_type TEXT NOT NULL,
        authority_name TEXT NOT NULL,
        reference_number TEXT,
        submission_date TEXT,
        current_status TEXT NOT NULL CHECK(current_status IN (
            'Draft',
            'Documents Pending',
            'Ready for Submission',
            'Submitted',
            'Under Review',
            'Clarification Required',
            'Approved',
            'Rejected',
            'Expired'
        )),
        assigned_to_id INTEGER,
        assigned_to_name TEXT,
        assigned_by_name TEXT,
        expected_approval_date TEXT,
        official_deadline TEXT,
        validity_expiry_date TEXT,
        renewal_required INTEGER DEFAULT 0,
        renewal_due_date TEXT,
        priority TEXT DEFAULT 'Medium' CHECK(priority IN ('Low', 'Medium', 'High', 'Critical')),
        remarks TEXT,
        internal_review_status TEXT DEFAULT 'None' CHECK(internal_review_status IN ('None', 'Pending Review', 'Review Approved', 'Changes Requested')),
        internal_reviewer_id INTEGER,
        internal_reviewer_name TEXT,
        internal_review_comments TEXT,
        fee_amount REAL DEFAULT 0.0,
        challan_number TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
        FOREIGN KEY (authority_id) REFERENCES authorities(id),
        FOREIGN KEY (assigned_to_id) REFERENCES users(id)
    );
    """)

    # Documents Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        document_code TEXT UNIQUE NOT NULL,
        title TEXT NOT NULL,
        project_id INTEGER NOT NULL,
        approval_id INTEGER,
        authority_name TEXT,
        category TEXT NOT NULL CHECK(category IN (
            'Application Forms',
            'Building Plans',
            'NOCs',
            'Registration Certificates',
            'Approval Letters',
            'Supporting Documents',
            'Renewal Documents'
        )),
        document_type TEXT NOT NULL,
        file_path TEXT NOT NULL,
        file_size TEXT NOT NULL,
        version TEXT DEFAULT 'v1.0',
        uploaded_by TEXT NOT NULL,
        upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        verification_status TEXT DEFAULT 'Pending' CHECK(verification_status IN ('Pending', 'Verified', 'Rejected')),
        verified_by TEXT,
        verification_date TEXT,
        verification_remarks TEXT,
        FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
        FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE SET NULL
    );
    """)

    # Activity Logs (Audit Trail)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS activity_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        approval_id INTEGER,
        project_id INTEGER,
        user_name TEXT NOT NULL,
        user_role TEXT NOT NULL,
        action_type TEXT NOT NULL,
        details TEXT NOT NULL,
        old_value TEXT,
        new_value TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE CASCADE,
        FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
    );
    """)

    # Notifications Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        message TEXT NOT NULL,
        type TEXT NOT NULL CHECK(type IN ('URGENT', 'WARNING', 'INFO', 'SUCCESS')),
        approval_id INTEGER,
        project_id INTEGER,
        is_read INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE CASCADE,
        FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
    );
    """)

    # Verified Statutory Deadlines Table (Section 6 Requirement)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS verified_deadlines (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        approval_id INTEGER NOT NULL,
        statutory_act_reference TEXT NOT NULL,
        entered_by TEXT NOT NULL,
        entered_date TEXT NOT NULL,
        verified_deadline_date TEXT NOT NULL,
        regulatory_notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE CASCADE
    );
    """)

    ensure_auth_schema(conn)
    ensure_notification_schema(conn)
    ensure_workflow_schema(conn)
    ensure_account_schema(conn)
    ensure_audit_schema(conn)
    from project_covers import ensure_project_cover_schema
    ensure_project_cover_schema(conn)
    from checklist import ensure_checklist_schema
    ensure_checklist_schema(conn)

    conn.commit()
    conn.close()

def initialize_development_database():
    """Create an empty schema in the development-data directory. Does not open the existing database."""
    path = development_db_path()
    reason = protected_database_reason(path)
    if reason:
        raise RuntimeError(f'Refusing to create the development database: {reason}')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    init_db(path)
    return path

if __name__ == '__main__':
    import sys
    if '--init-dev' in sys.argv:
        created = initialize_development_database()
        print(f'Development database initialized at {created}')
    else:
        print('No database was created or opened.')
        print(f'Existing database (unchanged by default): {legacy_db_path()}')
        print(f'Development database path: {development_db_path()}')
        print(f'Production database path (Linux): {production_db_path()}')
        print('Run with --init-dev to initialize an empty development database.')
        print('Set CSCD_DATABASE_PATH before starting the application to select a database.')
        print('See docs/DEPLOYMENT.md for Gunicorn on Linux.')
