"""
Automatic in-app reminders for approval due dates and renewal / expiry dates.

What it generates, per approval, from the real date columns of the approvals table:

  DUE_DATE         official_deadline        for approvals not yet filed (Draft, Documents
                                            Pending, Ready for Submission)
  RENEWAL_DUE      renewal_due_date         for approvals that track renewal, until they expire
  VALIDITY_EXPIRY  validity_expiry_date     for approvals that track renewal

Each stream produces a reminder exactly 30, 7 and 1 day before its date, and one more when the
date has passed (overdue / expired). A reminder whose day has already gone by is never created
late, except that "passed" notice. Due-date reminders stop once the application is filed (its
deadline has been met); renewal reminders skip Rejected ones (an Approved certificate is exactly
what needs renewing) and Expired ones, which the expiry notice already covers. The schema has no
"Cancelled" status.

Who receives what (only people connected to the approval, never everyone):
  * the assigned employee (Legal Executive, or a Legal Manager who owns it);
  * the Legal Manager who assigned it or is its internal reviewer; when no manager is linked to
    an approval at all, every active Legal Manager (nobody else would see it);
  * Legal Managers additionally get one daily org-wide summary, not the individual reminders.

De-duplication is enforced by a unique index on (recipient, approval, reminder type, milestone,
target date), so the daily scheduler, the command line tool and the manual trigger can overlap
or repeat without creating a second copy. Changing an approval's date makes new reminders
possible for the new date.
"""
import logging
import os
import re
import threading
from datetime import date, datetime, timedelta

import audit
from database import get_db_connection

log = logging.getLogger('cscd.notifications')

DUE_DATE = 'DUE_DATE'
RENEWAL_DUE = 'RENEWAL_DUE'
VALIDITY_EXPIRY = 'VALIDITY_EXPIRY'
SUMMARY = 'SUMMARY'

# Days before the date at which a reminder is created, and the name stored for it.
MILESTONE_DAYS = {30: '30_DAYS', 7: '7_DAYS', 1: '1_DAY'}
PASSED = 'PASSED'

# Approvals whose due date no longer matters.
DUE_DATE_CLOSED_STATUSES = ('Approved', 'Rejected', 'Expired')
# The only approvals whose official (submission) deadline can still be missed: not yet filed.
PRE_SUBMISSION_STATUSES = ('Draft', 'Documents Pending', 'Ready for Submission')
# Approvals that can never need renewal.
RENEWAL_EXCLUDED_STATUSES = ('Rejected',)

LEGAL_MANAGER = 'Legal Manager'
EXECUTIVE = 'Legal Executive'

_ISO = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')


# ----------------------------------------------------------------------------
# Dates
# ----------------------------------------------------------------------------
def parse_date(value):
    """A valid 'YYYY-MM-DD' string as a date, or None for NULL, blank or malformed values."""
    if not isinstance(value, str) or not _ISO.match(value.strip()):
        return None
    try:
        return datetime.strptime(value.strip(), '%Y-%m-%d').date()
    except ValueError:
        return None


def app_today():
    """The application's current date. CSCD_TODAY (YYYY-MM-DD) pins it for testing; otherwise
    it is the real local date."""
    override = os.environ.get('CSCD_TODAY', '').strip()
    if override:
        parsed = parse_date(override)
        if parsed is None:
            raise ValueError(f"CSCD_TODAY must be a valid date in YYYY-MM-DD format, got {override!r}.")
        return parsed
    return date.today()


def _fmt(d):
    """Human-readable calendar date for notification titles/messages (DD/MM/YYYY)."""
    return d.strftime('%d/%m/%Y')


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


# ----------------------------------------------------------------------------
# Eligibility
# ----------------------------------------------------------------------------
def _renewal_tracked(row):
    try:
        required = int(row['renewal_required'] or 0) == 1
    except (TypeError, ValueError):
        required = False
    return row['current_status'] not in RENEWAL_EXCLUDED_STATUSES and (required or row['current_status'] == 'Expired')


def _streams(row, renewal_filed=False):
    """(reminder_type, target date) pairs this approval produces reminders for. Missing or
    invalid dates are simply absent. Once a renewal application has been filed with the
    authority the "renewal due" reminders stop (that date has been met); the validity expiry
    reminders continue until the renewal is approved and the dates move."""
    out = []
    if row['current_status'] in PRE_SUBMISSION_STATUSES:
        d = parse_date(row['official_deadline'])
        if d:
            out.append((DUE_DATE, d))
    if _renewal_tracked(row):
        d = parse_date(row['renewal_due_date'])
        if d and not renewal_filed and row['current_status'] != 'Expired':
            out.append((RENEWAL_DUE, d))
        d = parse_date(row['validity_expiry_date'])
        if d:
            out.append((VALIDITY_EXPIRY, d))
    return out


def _milestone(days_left):
    if days_left < 0:
        return PASSED
    return MILESTONE_DAYS.get(days_left)


# ----------------------------------------------------------------------------
# Recipients
# ----------------------------------------------------------------------------
def _load_users(conn):
    users = {}
    for r in conn.execute("SELECT id, name, role, active FROM users"):
        if r['active'] is None or int(r['active']) == 1:
            users[r['id']] = {'id': r['id'], 'name': r['name'], 'role': r['role']}
    return users


load_users = _load_users


def decision_maker_ids(users):
    """Active Legal Managers: the people who decide expedite requests and sign off work."""
    return {u['id'] for u in users.values() if u['role'] == LEGAL_MANAGER}


def create_notifications(conn, approval_id, project_id, title, message, kind, recipient_ids, today=None,
                         reminder_type=None, milestone=None, target_date=None, dedupe_key=None):
    """One targeted in-app notification per recipient. With a dedupe_key the same notification
    (recipient, approval, key) is never created twice. Runs in the caller's transaction and
    returns how many were created. Recipients outside the project's location are dropped,
    whatever their role or assignment."""
    from locations import ensure_location_schema, filter_recipient_ids
    ensure_location_schema(conn)
    always = set()
    if approval_id:
        try:
            from assignees import list_assignees, assignee_ids_for
            always |= set(assignee_ids_for(conn, approval_id))
        except Exception:
            pass
        row = conn.execute("SELECT assigned_to_id FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        if row and row['assigned_to_id']:
            always.add(row['assigned_to_id'])
    recipient_ids = filter_recipient_ids(conn, recipient_ids, project_id, always_include=always)
    created_on = (today or app_today()).isoformat()
    created_at = f"{created_on} {datetime.now().strftime('%H:%M:%S')}"
    created = 0
    for uid in sorted(set(recipient_ids)):
        cur = conn.execute("""
            INSERT OR IGNORE INTO notifications
                (title, message, type, approval_id, project_id, is_read, created_at,
                 recipient_user_id, reminder_type, milestone, target_date, dedupe_key)
            VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
        """, (title, message, kind, approval_id, project_id, created_at, uid,
              reminder_type, milestone, target_date, dedupe_key))
        created += cur.rowcount
    return created


def approval_recipients(row, users, conn=None):
    """User ids that should receive reminders about this approval (location-filtered when conn given)."""
    ids = set()
    supervisors = set()

    assignee = users.get(row['assigned_to_id'])
    if assignee and assignee['role'] in (EXECUTIVE, LEGAL_MANAGER):
        ids.add(assignee['id'])
        if assignee['role'] == LEGAL_MANAGER:
            supervisors.add(assignee['id'])

    # Multi-assignee: include everyone on the approval when the assignee table is in sync
    # with assigned_to_id. Unassigned rows (and legacy column-only writes) ignore stale rows.
    if conn is not None and 'id' in row.keys():
        try:
            from assignees import list_assignees
            people = list_assignees(conn, row['id'])
            person_ids = {p['id'] for p in people}
            aid = row['assigned_to_id']
            if people and aid is not None and aid in person_ids:
                for person in people:
                    if person.get('role') in (EXECUTIVE, LEGAL_MANAGER) and person.get('active', 1) in (1, None, True):
                        ids.add(person['id'])
                        if person['role'] == LEGAL_MANAGER:
                            supervisors.add(person['id'])
        except Exception:
            pass

    by_name = (row['assigned_by_name'] or '').strip().lower()
    if by_name:
        matches = [u for u in users.values()
                   if u['name'].strip().lower() == by_name and u['role'] == LEGAL_MANAGER]
        if len(matches) == 1:  # an ambiguous name is not used to guess a recipient
            supervisors.add(matches[0]['id'])

    reviewer = users.get(row['internal_reviewer_id'])
    if reviewer and reviewer['role'] == LEGAL_MANAGER:
        supervisors.add(reviewer['id'])

    # Assignees on the case always receive alerts (location does not block them).
    assignee_ids = set(ids)

    ids |= supervisors
    if not supervisors:
        # No manager is linked to this approval: it would otherwise reach no supervisor.
        ids |= {u['id'] for u in users.values() if u['role'] == LEGAL_MANAGER}

    if conn is not None:
        from locations import ensure_location_schema, filter_recipient_ids
        ensure_location_schema(conn)
        project_id = row['project_id'] if 'project_id' in row.keys() else None
        ids = set(filter_recipient_ids(
            conn, ids, project_id, users_by_id=users, always_include=assignee_ids))
    return ids


# ----------------------------------------------------------------------------
# Message text
# ----------------------------------------------------------------------------
_LABELS = {
    DUE_DATE: ('Due', 'due date'),
    RENEWAL_DUE: ('Renewal due', 'renewal due date'),
    VALIDITY_EXPIRY: ('Validity expires', 'validity expiry date'),
}


def _build(reminder_type, milestone, target, today, row):
    days_left = (target - today).days
    head, noun = _LABELS[reminder_type]
    approval = row['approval_type'] or row['approval_code']
    project = row['project_name'] or 'project'
    # Titles lead with the human-readable approval and project (codes stay in detail views).
    headline = f"{approval} — {project}"
    subject = f"{row['approval_type']} ({row['authority_name']}) for {row['project_name']}"

    if milestone == PASSED:
        ago = _plural(abs(days_left), 'day')
        if reminder_type == DUE_DATE:
            title = f"Overdue: {headline}"
            message = f"{subject} was due on {_fmt(target)} ({ago} ago) and is still {row['current_status']}."
        elif reminder_type == RENEWAL_DUE:
            title = f"Renewal overdue: {headline}"
            message = f"The renewal of {subject} was due on {_fmt(target)} ({ago} ago)."
        else:
            title = f"Expired: {headline}"
            message = f"The validity of {subject} expired on {_fmt(target)} ({ago} ago)."
        return title, message, 'URGENT'

    when = 'tomorrow' if days_left == 1 else f"in {days_left} days"
    title = f"{head} {when}: {headline}"
    message = f"{subject}: the {noun} is {_fmt(target)}. Current status: {row['current_status']}."
    kind = {30: 'INFO', 7: 'WARNING', 1: 'URGENT'}[days_left]
    return title, message, kind


# ----------------------------------------------------------------------------
# Summary for Legal Manager
# ----------------------------------------------------------------------------
def _summary(rows, today):
    total = len(rows)
    approved = sum(1 for r in rows if r['current_status'] == 'Approved')
    rejected = sum(1 for r in rows if r['current_status'] == 'Rejected')
    open_rows = [r for r in rows if r['current_status'] not in DUE_DATE_CLOSED_STATUSES]
    overdue = due_7 = renew_30 = renew_passed = unassigned = 0
    for r in rows:
        for rtype, target in _streams(r):
            left = (target - today).days
            if rtype == DUE_DATE:
                if left < 0:
                    overdue += 1
                elif left <= 7:
                    due_7 += 1
            else:
                if left < 0:
                    renew_passed += 1
                elif left <= 30:
                    renew_30 += 1
    for r in open_rows:
        if not r['assigned_to_id']:
            unassigned += 1
    return {
        'total': total, 'approved': approved, 'rejected': rejected, 'in_progress': len(open_rows),
        'overdue': overdue, 'due_7': due_7,
        'renew_30': renew_30, 'renew_passed': renew_passed, 'unassigned': unassigned,
    }


def _summary_message(s, today, include_unassigned):
    pct = round(s['approved'] / s['total'] * 100) if s['total'] else 0
    parts = [
        f"{_plural(s['overdue'], 'approval')} overdue",
        f"{s['due_7']} due within 7 days",
        f"{s['renew_30']} renewal/expiry dates within 30 days",
        f"{s['renew_passed']} renewal/expiry dates passed",
    ]
    if include_unassigned:
        parts.append(f"{s['unassigned']} open without an assignee")
    return (f"As of {_fmt(today)}: {s['approved']} of {s['total']} approvals approved ({pct}%), "
            f"{s['in_progress']} in progress. " + "; ".join(parts) + ".")


# ----------------------------------------------------------------------------
# The daily check
# ----------------------------------------------------------------------------
def plan_notifications(conn, today):
    """The notifications the daily check would create for `today`, before de-duplication."""
    from locations import ensure_location_schema, user_location_ids, user_may_receive_for_project
    ensure_location_schema(conn)

    rows = conn.execute("""
        SELECT a.id, a.approval_code, a.approval_type, a.authority_name, a.project_id,
               a.current_status, a.assigned_to_id, a.assigned_by_name, a.internal_reviewer_id,
               a.official_deadline, a.validity_expiry_date, a.renewal_required, a.renewal_due_date,
               p.name AS project_name, p.location_id AS project_location_id,
               EXISTS(SELECT 1 FROM renewals r WHERE r.approval_id = a.id
                      AND r.status IN ('Submitted', 'Under Review', 'Clarification Required')) AS renewal_filed
        FROM approvals a JOIN projects p ON p.id = a.project_id
        ORDER BY a.id
    """).fetchall()
    users = _load_users(conn)
    planned = []

    for row in rows:
        streams = []
        for rtype, target in _streams(row, bool(row['renewal_filed'])):
            ms = _milestone((target - today).days)
            if ms:
                streams.append((rtype, ms, target))
        if not streams:
            continue
        recipients = approval_recipients(row, users, conn=conn)
        for rtype, ms, target in streams:
            title, message, kind = _build(rtype, ms, target, today, row)
            for uid in sorted(recipients):
                planned.append({
                    'recipient_user_id': uid, 'approval_id': row['id'], 'project_id': row['project_id'],
                    'type': kind, 'title': title, 'message': message,
                    'reminder_type': rtype, 'milestone': ms, 'target_date': target.isoformat(),
                    'dedupe_key': f"{rtype}:{ms}:{target.isoformat()}",
                    'approval_code': row['approval_code'],
                })

    # Daily summary: each Legal Manager sees compliance for their own cities only.
    for u in users.values():
        if u['role'] != LEGAL_MANAGER:
            continue
        allowed = user_location_ids(conn, u['id'], u['role'], apply_city=False)
        stats = _summary([r for r in rows if r['project_location_id'] in allowed], today)
        if stats['overdue'] + stats['due_7'] + stats['renew_30'] + stats['renew_passed'] <= 0:
            continue
        urgent = stats['overdue'] > 0 or stats['renew_passed'] > 0
        planned.append({
            'recipient_user_id': u['id'], 'approval_id': None, 'project_id': None,
            'type': 'WARNING' if urgent else 'INFO',
            'title': f"Daily compliance summary - {_fmt(today)}",
            'message': _summary_message(stats, today, include_unassigned=True),
            'reminder_type': SUMMARY, 'milestone': today.isoformat(), 'target_date': today.isoformat(),
            'dedupe_key': f"{SUMMARY}:{today.isoformat()}", 'approval_code': None,
        })
    return planned


def run_notification_check(conn, today=None, trigger='scheduler', dry_run=False):
    """Create today's reminders. Safe to run any number of times for the same date.

    Returns {'run_date', 'created', 'duplicates', 'notifications': [...]}. With dry_run=True
    nothing is written and 'created' counts what would be created."""
    today = today or app_today()
    planned = plan_notifications(conn, today)
    created = []
    duplicates = 0
    now_time = datetime.now().strftime('%H:%M:%S')
    created_at = f"{today.isoformat()} {now_time}"

    for item in planned:
        exists = conn.execute(
            "SELECT 1 FROM notifications WHERE recipient_user_id = ? AND COALESCE(approval_id, 0) = ? AND dedupe_key = ?",
            (item['recipient_user_id'], item['approval_id'] or 0, item['dedupe_key'])).fetchone()
        if exists:
            duplicates += 1
            continue
        if not dry_run:
            cur = conn.execute("""
                INSERT OR IGNORE INTO notifications
                    (title, message, type, approval_id, project_id, is_read, created_at,
                     recipient_user_id, reminder_type, milestone, target_date, dedupe_key)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
            """, (item['title'], item['message'], item['type'], item['approval_id'], item['project_id'],
                  created_at, item['recipient_user_id'], item['reminder_type'], item['milestone'],
                  item['target_date'], item['dedupe_key']))
            if cur.rowcount == 0:  # another run inserted it between the check and the insert
                duplicates += 1
                continue
        created.append(item)

    email_result = None
    try:
        from mail import send_deadline_emails
        if dry_run:
            # Plan SMTP recipients for the CLI; do not send and do not write email_dispatches.
            email_result = send_deadline_emails(conn, today=today, trigger=trigger, dry_run=True)
        else:
            conn.execute(
                "INSERT INTO notification_runs (run_date, started_at, trigger_source, created_count, skipped_duplicates) "
                "VALUES (?, ?, ?, ?, ?)",
                (today.isoformat(), datetime.now().strftime('%Y-%m-%d %H:%M:%S'), trigger, len(created), duplicates))
            audit.record(conn, 'NOTIFICATION_CHECK_RUN',
                         f"Reminder check ({trigger}) for {today.isoformat()}: {len(created)} created, {duplicates} already existed.",
                         'SYSTEM', entity_type='system', entity_label='Reminder check')
            # Commit in-app work before SMTP so login and other writers are not blocked
            # for the minutes it can take to send a batch of emails.
            conn.commit()
            # SMTP emails for validity / renewal dates. Failures must not roll back in-app reminders.
            email_result = send_deadline_emails(conn, today=today, trigger=trigger, dry_run=False)
            conn.commit()
    except Exception:
        log.exception('Deadline email dispatch failed; in-app reminders were still saved.')
        if not dry_run:
            try:
                conn.commit()
            except Exception:
                log.exception('Could not commit in-app reminders after an email failure.')
    return {'run_date': today.isoformat(), 'created': len(created), 'duplicates': duplicates,
            'notifications': created, 'dry_run': dry_run, 'emails': email_result}


def run_check_on_database(trigger, today=None, dry_run=False):
    """Open the configured database, run the daily maintenance (automatic expiry and priority
    escalation, skipped for a dry run) and then the reminder check, and close it."""
    conn = get_db_connection()
    try:
        if not dry_run:
            from workflow import run_maintenance   # imported here: workflow imports this module
            run_maintenance(conn, today or app_today(), force=True)
        return run_notification_check(conn, today=today, trigger=trigger, dry_run=dry_run)
    finally:
        conn.close()


# ----------------------------------------------------------------------------
# Background scheduling
# ----------------------------------------------------------------------------
def parse_run_time(text):
    """'HH:MM' as (hour, minute). Raises ValueError for anything else."""
    m = re.match(r'^([01]?[0-9]|2[0-3]):([0-5][0-9])$', (text or '').strip())
    if not m:
        raise ValueError(f"CSCD_NOTIFY_TIME must be HH:MM (24-hour), got {text!r}.")
    return int(m.group(1)), int(m.group(2))


class DailyScheduler(threading.Thread):
    """Runs the check once when the server starts (catching up for today) and then once every
    day at or after the configured time, for as long as the server process is running. It uses
    its own database connection, and the unique index makes overlapping runs harmless."""

    def __init__(self, hour=7, minute=0, poll_seconds=30):
        super().__init__(name='cscd-daily-notifications', daemon=True)
        self.hour, self.minute = hour, minute
        self.poll_seconds = poll_seconds
        self.stop_event = threading.Event()
        self.last_run_day = None

    def _check(self, trigger):
        try:
            result = run_check_on_database(trigger)
            log.info('Notification check (%s) for %s: %d created, %d already existed.',
                     trigger, result['run_date'], result['created'], result['duplicates'])
        except Exception:  # never let one failure stop the daily schedule
            log.exception('Notification check (%s) failed; it will be retried at the next opportunity.', trigger)
            return False
        return True

    def tick(self, now=None):
        """One scheduling step: run the daily check if today's run time has been reached and
        today has not been checked yet. A failed check is retried on the next tick."""
        now = now or datetime.now()
        due = (now.hour, now.minute) >= (self.hour, self.minute)
        if due and self.last_run_day != now.date():
            if self._check('daily'):
                self.last_run_day = now.date()

    def run(self):
        if self._check('startup'):
            self.last_run_day = datetime.now().date()
        while not self.stop_event.wait(self.poll_seconds):
            self.tick()

    def stop(self):
        self.stop_event.set()


def start_scheduler():
    """Start the daily scheduler thread (once per process). Disabled by CSCD_DISABLE_SCHEDULER=yes."""
    if os.environ.get('CSCD_DISABLE_SCHEDULER', '').strip().lower() in ('yes', 'true', '1'):
        log.info('Daily notification scheduler disabled by CSCD_DISABLE_SCHEDULER.')
        return None
    hour, minute = parse_run_time(os.environ.get('CSCD_NOTIFY_TIME', '07:00'))
    scheduler = DailyScheduler(hour, minute)
    scheduler.start()
    log.info('Daily notification scheduler started (runs at %02d:%02d and at startup).', hour, minute)
    return scheduler
