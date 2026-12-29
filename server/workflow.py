"""
Business rules for the approval workflow, priority escalation, expedite requests, renewals and
regulatory date tracking. This module holds the rules and the database helpers that apply them;
the HTTP routes live in app.py (status, internal review) and lifecycle.py (priority, expedite,
renewals).

Everything here works on the database connection it is given and never opens the original
legal_approvals.db: the application refuses to start against that file.

Workflow statuses (unchanged; they are enforced by the database as well)
    Ready for Submission -> Submitted -> Under Review -> Approved / Rejected
    (Draft / Documents Pending remain for older records and review rollbacks)
          -> Clarification Required -> Approved / Rejected;  Approved -> Expired

Rules enforced by the server (see TRANSITIONS and check_transition)
  * only the transitions listed below are allowed; the same status twice is refused;
  * Ready for Submission needs at least one attached document;
  * Submitted needs the internal legal review signed off ("Review Approved");
  * Approved needs the authority's reference number (and a future validity date when the
    approval tracks renewal);
  * Clarification Required, Rejected and reopening a rejected approval need remarks;
  * a Rejected approval can be reopened (back to Draft) only by a Legal Manager;
  * an Expired certificate leaves that state only when its renewal is approved.

Priority (see _apply_priority and priority_floor)
    By default the priority comes from the dates alone, recalculated every day and on every date
    or status change (Low when no governing date is within 30 days):
        past the date or within 7 days -> Critical, within 15 days -> High, within 30 days -> Medium
    When a Legal Manager or the assigned executive picks a level, `priority_manual` is set and
    their choice (`base_priority`) stands, higher or lower than the dates, until they hand it back
    to the dates ("Auto"). An expedited case is always Critical.
    The governing date is the official deadline for approvals still in progress, and the renewal
    due date / validity expiry date for Approved approvals that track renewal. Rejected, Expired
    and Approved approvals without renewal tracking are never escalated.

Automatic expiry
    An Approved approval whose validity expiry date has passed becomes Expired (logged as an
    automated change).
"""
from datetime import datetime, timedelta, date as date_cls
import calendar
import re

from notifications import create_notifications, decision_maker_ids, load_users, approval_recipients


def days_label(n):
    """'1 day' / '4 days' — never '1 day(s)'."""
    count = abs(int(n))
    return '1 day' if count == 1 else f'{count} days'


def indefinite_article(word):
    """'an' before Approved / Expired / Under Review; 'a' otherwise."""
    first = (word or '').lstrip()[:1].lower()
    return 'an' if first in 'aeiou' else 'a'

STATUSES = (
    'Draft', 'Documents Pending', 'Ready for Submission', 'Submitted',
    'Under Review', 'Clarification Required', 'Approved', 'Rejected', 'Expired',
)
CLOSED_STATUSES = ('Approved', 'Rejected', 'Expired')
OPEN_STATUSES = tuple(s for s in STATUSES if s not in CLOSED_STATUSES)

MANAGER = 'Legal Manager'
PRIVILEGED_ROLES = (MANAGER,)

# Every allowed move. Anything not listed is refused by the server.
TRANSITIONS = {
    # Prep stages remain valid for older records, but day-to-day flow is
    # Ready → Submitted → Under Review → Approved / Rejected.
    'Draft': ('Ready for Submission', 'Submitted'),
    'Documents Pending': ('Ready for Submission', 'Submitted'),
    'Ready for Submission': ('Submitted', 'Under Review'),
    'Submitted': ('Under Review', 'Clarification Required', 'Approved', 'Rejected'),
    'Under Review': ('Clarification Required', 'Approved', 'Rejected'),
    'Clarification Required': ('Under Review', 'Submitted', 'Approved', 'Rejected'),
    'Approved': ('Expired',),
    'Rejected': (),
    'Expired': (),
}
# Extra moves only a Legal Manager may make.
PRIVILEGED_TRANSITIONS = {
    'Rejected': ('Draft',),        # re-open after a fresh revision
}
REMARKS_REQUIRED = ('Clarification Required', 'Rejected')

REVIEW_STATUSES = ('None', 'Pending Review', 'Review Approved', 'Changes Requested')

PRIORITIES = ('Low', 'Medium', 'High', 'Critical')
_RANK = {p: i for i, p in enumerate(PRIORITIES)}

DATE_FIELDS = ('submission_date', 'expected_approval_date', 'official_deadline',
               'validity_expiry_date', 'renewal_due_date')
DATE_LABELS = {
    'submission_date': 'Submission date',
    'expected_approval_date': 'Expected approval date',
    'official_deadline': 'Official statutory deadline',
    'validity_expiry_date': 'Validity / expiry date',
    'renewal_due_date': 'Renewal due date',
}
# The dates a verified regulatory entry can set.
REGULATORY_DATE_TYPES = ('official_deadline', 'validity_expiry_date', 'renewal_due_date')

# Renewal statuses that mean a renewal application is with (or has been filed with) the authority.
RENEWAL_FILED_STATUSES = ('Submitted', 'Under Review', 'Clarification Required')

AUTOMATED = 'Automated'
SYSTEM_NAME = 'System'

_ISO = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------
def parse_date(value):
    """A valid 'YYYY-MM-DD' string as a date, or None for NULL, blank or malformed values."""
    if not isinstance(value, str) or not _ISO.match(value.strip()):
        return None
    try:
        return datetime.strptime(value.strip(), '%Y-%m-%d').date()
    except ValueError:
        return None


def is_closed(status):
    return status in CLOSED_STATUSES


def _text(value):
    return (value or '').strip() if isinstance(value, str) else ''


def log_activity(conn, approval, user_name, user_role, action_type, details, old_value=None, new_value=None):
    conn.execute("""
        INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (approval['id'], approval['project_id'], user_name, user_role, action_type, details, old_value, new_value))


def log_automated(conn, approval, action_type, details, old_value=None, new_value=None):
    log_activity(conn, approval, SYSTEM_NAME, AUTOMATED, action_type, details, old_value, new_value)


# ----------------------------------------------------------------------------
# Status transitions
# ----------------------------------------------------------------------------
def allowed_next_statuses(status, role):
    """Statuses this role may move an approval from `status` to (before the gates below)."""
    allowed = list(TRANSITIONS.get(status, ()))
    if role in PRIVILEGED_ROLES:
        allowed += list(PRIVILEGED_TRANSITIONS.get(status, ()))
    return allowed


def _document_count(conn, approval_id):
    return conn.execute("SELECT COUNT(*) FROM documents WHERE approval_id = ?", (approval_id,)).fetchone()[0]


def hard_blocker(conn, approval, new_status):
    """Why a move cannot happen yet because of the approval's own state (documents, review
    sign-off), independent of what is typed into the form. None when nothing blocks it."""
    if new_status == 'Ready for Submission' and _document_count(conn, approval['id']) == 0:
        return 'Attach at least one document before marking the approval Ready for Submission.'
    if new_status == 'Submitted':
        review = approval['internal_review_status'] or 'None'
        if review == 'Changes Requested':
            return ('The internal legal review asked for changes. Those changes must be resolved and the '
                    'review must be signed off (Review Approved) before the approval can be submitted.')
        if review != 'Review Approved':
            return ('Internal legal review sign-off (Review Approved) by a Legal Manager is '
                    'required before the approval can be submitted.')
    if new_status == 'Approved':
        if _document_count(conn, approval['id']) == 0:
            return 'Upload at least one supporting document before marking the approval Approved.'
        review = approval['internal_review_status'] or 'None'
        if review != 'Review Approved':
            return ('Manager sign-off (internal review = Review Approved) is required before '
                    'marking the approval Approved.')
    return None


def form_requirements(approval, new_status):
    """Fields the person must supply for this move (what the form has to collect)."""
    needs = []
    if new_status in REMARKS_REQUIRED or (approval['current_status'] == 'Rejected' and new_status == 'Draft'):
        needs.append('remarks')
    if new_status == 'Approved':
        if not _text(approval['reference_number']):
            needs.append('reference_number')
        # Renewal tracking starts at Approved — collect certificate dates then.
        if not parse_date(_row_get(approval, 'certificate_issue_date')):
            needs.append('certificate_issue_date')
        if not parse_date(approval['validity_expiry_date']):
            needs.append('validity_expiry_date')
        if _row_get(approval, 'authority_lead_period') in (None, ''):
            needs.append('authority_lead_period')
    return needs


def describe_transitions(conn, approval, role):
    """What the status form needs: every status with whether this role may move there, what
    blocks it, and what has to be filled in."""
    current = approval['current_status']
    allowed = allowed_next_statuses(current, role)
    out = []
    for status in STATUSES:
        if status == current:
            continue
        is_allowed = status in allowed
        out.append({
            'status': status,
            'allowed': is_allowed,
            'blocked_reason': hard_blocker(conn, approval, status) if is_allowed else _not_allowed_reason(current, status, role),
            'requires': form_requirements(approval, status) if is_allowed else [],
        })
    return out


def _not_allowed_reason(current, new_status, role):
    if current == 'Rejected' and new_status == 'Draft':
        return 'Only a Legal Manager can reopen a rejected approval.'
    if current == 'Expired':
        return 'An expired certificate is brought back by an approved renewal, not by changing the status.'
    if new_status == 'Expired':
        return 'An approval becomes Expired only after it has been Approved.'
    nxt = allowed_next_statuses(current, role)
    return f"Not a valid next step from {current}." + (f" Allowed: {', '.join(nxt)}." if nxt else '')


def check_transition(conn, approval, new_status, role, supplied, today):
    """None when the move is allowed, otherwise (http_status, message) to show the user: 409 when
    the approval's state does not allow the move, 400 when the request is missing something.

    `supplied` holds what the request provides: remarks, reference_number, validity_expiry_date
    (already validated as a date or None). Stored values fill in anything not supplied."""
    current = approval['current_status']
    if new_status == current:
        return 409, f"The approval is already {current}."
    if new_status not in allowed_next_statuses(current, role):
        return 409, _not_allowed_reason(current, new_status, role)

    blocker = hard_blocker(conn, approval, new_status)
    if blocker:
        return 409, blocker

    if new_status in REMARKS_REQUIRED or (current == 'Rejected' and new_status == 'Draft'):
        if not _text(supplied.get('remarks')):
            return 400, (f"Remarks are required to move an approval to {new_status}." if new_status != 'Draft'
                         else 'Remarks are required to reopen a rejected approval.')

    if new_status == 'Approved':
        reference = _text(supplied.get('reference_number')) or _text(approval['reference_number'])
        if not reference:
            return 400, "Enter the authority's reference number before marking the approval Approved."
        issue = parse_date(supplied.get('certificate_issue_date')) or parse_date(
            _row_get(approval, 'certificate_issue_date'))
        if not issue:
            return 400, 'Enter the certificate issue date when marking the approval Approved.'
        validity = parse_date(supplied.get('validity_expiry_date')) or parse_date(approval['validity_expiry_date'])
        if not validity:
            return 400, 'Enter the validity / expiry date when marking the approval Approved (renewal tracking starts here).'
        if validity < today:
            return 400, ('The validity expiry date is already in the past, so the approval would expire '
                         'immediately. Enter the correct validity date.')
        if validity < issue:
            return 400, 'Validity expiry date cannot be before the certificate issue date.'
        lead_raw = supplied.get('authority_lead_period')
        if lead_raw in (None, ''):
            # Allow an already-stored lead period on the row.
            if _row_get(approval, 'authority_lead_period') in (None, ''):
                return 400, 'Enter the renewal lead period when marking the approval Approved.'
        else:
            try:
                lead_n = int(lead_raw)
            except (TypeError, ValueError):
                return 400, 'Renewal lead period must be a whole number.'
            if lead_n < 1:
                return 400, 'Renewal lead period must be at least 1.'
    return None


def cancel_pending_expedites(conn, approval, reason, today=None):
    """Closing an approval makes any undecided expedite request pointless; cancel it."""
    rows = conn.execute(
        "SELECT id FROM expedite_requests WHERE approval_id = ? AND status = 'Pending'", (approval['id'],)).fetchall()
    for row in rows:
        conn.execute("""
            UPDATE expedite_requests SET status = 'Cancelled', decided_at = CURRENT_TIMESTAMP,
                   decided_by_name = ?, decided_by_role = ?, decision_remarks = ?
            WHERE id = ?
        """, (SYSTEM_NAME, AUTOMATED, reason, row['id']))
    return len(rows)


def end_expedite(conn, approval_id, today, closing_status=None, user_name=SYSTEM_NAME, user_role=AUTOMATED):
    """An approval that is Approved, Rejected or Expired is no longer being rushed, so it stops
    carrying the Expedited flag and the Critical priority the expedite gave it. The expedite
    request rows, their decisions and the earlier activity entries are kept as history; the request
    that put the flag on is stamped with when and why it ended. Returns True if an expedite ended.
    Runs in the caller's transaction."""
    row = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if row is None or not int(row['expedited'] or 0) or row['current_status'] not in CLOSED_STATUSES:
        return False
    status = closing_status or row['current_status']
    request = conn.execute("""
        SELECT id, previous_base_priority, previous_priority FROM expedite_requests
        WHERE approval_id = ? AND status = 'Approved' AND ended_at IS NULL ORDER BY id DESC LIMIT 1
    """, (approval_id,)).fetchone()
    # Return to the priority a person had chosen before the expedite. Older requests did not store
    # it; fall back to what the case was before, and never back to Critical (that was the expedite).
    restored = None
    if request is not None:
        for candidate in (request['previous_base_priority'], request['previous_priority']):
            if candidate in _RANK and candidate != 'Critical':
                restored = candidate
                break
    restored = restored or 'Medium'
    old_priority = row['priority']
    conn.execute("UPDATE approvals SET expedited = 0, base_priority = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                 (restored, approval_id))
    if request is not None:
        conn.execute("UPDATE expedite_requests SET ended_at = CURRENT_TIMESTAMP, ended_reason = ? WHERE id = ?",
                     (f"The approval is now {status}.", request['id']))
    recalculate_priority(conn, approval_id, today, log=False)
    after = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    log_activity(conn, row, user_name, user_role, 'EXPEDITE_ENDED',
                 f"Expedite ended because the approval is now {status}. The Expedited flag was removed and priority "
                 f"returned from {old_priority} to {after['priority']}. The expedite history is kept.",
                 old_priority, after['priority'])
    return True


def end_closed_expedites(conn, today):
    """Ends the expedite on every closed approval that still carries the flag (cases closed before
    this rule existed). Idempotent. Returns how many were ended."""
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM approvals WHERE expedited = 1 AND current_status IN ('Approved', 'Rejected', 'Expired')")]
    return sum(1 for approval_id in ids if end_expedite(conn, approval_id, today))


# ----------------------------------------------------------------------------
# Automatic priority escalation
# ----------------------------------------------------------------------------
def higher_priority(a, b):
    return a if _RANK.get(a, 1) >= _RANK.get(b, 1) else b


def governing_date(row, renewal_filed=False):
    """(label, date) that drives automatic escalation for this approval, or None."""
    status = row['current_status']
    if status in OPEN_STATUSES:
        d = parse_date(row['official_deadline'])
        return ('Official deadline', d) if d else None
    if status == 'Approved' and int(row['renewal_required'] or 0) == 1:
        candidates = []
        if not renewal_filed:    # once the renewal is filed, the renewal due date has been met
            d = parse_date(row['renewal_due_date'])
            if d:
                candidates.append(('Renewal due date', d))
        d = parse_date(row['validity_expiry_date'])
        if d:
            candidates.append(('Validity expiry', d))
        if candidates:
            return min(candidates, key=lambda c: c[1])
    return None


# An approval still with the authority (Submitted, Under Review or Clarification Required) this many
# days or more after its submission date needs a follow-up with the department.
FOLLOWUP_DAYS = 25

# Pre-filing stages: submission deadline tracking applies here.
PRE_SUBMISSION_STATUSES = ('Draft', 'Documents Pending', 'Ready for Submission')
# Once filed with the authority (or closed), the case is not a "submission delay".
POST_SUBMISSION_STATUSES = (
    'Submitted', 'Under Review', 'Clarification Required', 'Approved', 'Rejected', 'Expired'
)

# The one definition of "renewal due" behind the Deadlines card, the dashboard count and the lists.
RENEWAL_WINDOW_DAYS = 90
RENEWAL_DUE_SOON_DAYS = 30
RENEWAL_TRACKED_STATUSES = ('Approved', 'Expired')


def submission_delay_days(row, today):
    """Days past the official submission deadline, or None when not delayed.

    The status decides whether the application has been filed: once it is Submitted (or any
    later stage) it leaves this bucket. A submission date typed on a Draft / Documents Pending /
    Ready for Submission approval is not a filing, so it never hides the delay.
    """
    deadline = parse_date(_row_get(row, 'official_deadline'))
    if not deadline or deadline >= today:
        return None
    if _row_get(row, 'current_status') not in PRE_SUBMISSION_STATUSES:
        return None
    return (today - deadline).days


def submission_due_soon_days(row, today, window_days=30):
    """Days until the official submission deadline for a still-unfiled case, or None."""
    deadline = parse_date(_row_get(row, 'official_deadline'))
    status = _row_get(row, 'current_status')
    if not deadline or status not in PRE_SUBMISSION_STATUSES:
        return None
    days = (deadline - today).days
    if days < 0 or days > window_days:
        return None
    return days


def categorize_renewal_watch(watch):
    """Bucket label for renewal_watch() results: expired / overdue / due_soon / upcoming."""
    if not watch:
        return None
    if watch.get('expired'):
        return 'expired'
    days = watch.get('days_left')
    if days is None:
        return None
    if days < 0:
        return 'overdue'
    if days <= RENEWAL_DUE_SOON_DAYS:
        return 'due_soon'
    if days <= RENEWAL_WINDOW_DAYS:
        return 'upcoming'
    return None

# Authority lead period: how far before validity expiry renewal preparation should start.
# Used to recommend a Renewal Due Date; the stored due date stays editable.
LEAD_PERIOD_UNITS = ('days', 'months')
DEFAULT_LEAD_PERIOD = 90
DEFAULT_LEAD_UNIT = 'days'
MAX_LEAD_PERIOD_DAYS = 3650
MAX_LEAD_PERIOD_MONTHS = 120


def _shift_calendar_months(d, months):
    """Move a date by a signed number of calendar months, clamping the day to the target month."""
    year = d.year + (d.month - 1 + months) // 12
    month = (d.month - 1 + months) % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date_cls(year, month, day)


def parse_lead_period(value, unit=None):
    """Validate an authority lead period. Returns ((int_value, unit), None) or (None, error).

    Blank / missing values become (None, DEFAULT_LEAD_UNIT) with no error so callers can fall
    back to the system default when recommending a due date."""
    raw_unit = (unit or DEFAULT_LEAD_UNIT)
    if isinstance(raw_unit, str):
        raw_unit = raw_unit.strip().lower() or DEFAULT_LEAD_UNIT
    else:
        raw_unit = DEFAULT_LEAD_UNIT
    if raw_unit not in LEAD_PERIOD_UNITS:
        return None, f"Authority lead period unit must be one of {list(LEAD_PERIOD_UNITS)}."

    if value is None or (isinstance(value, str) and not value.strip()):
        return (None, raw_unit), None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None, 'Authority lead period must be a whole number of days or months.'
    if number < 1:
        return None, 'Authority lead period must be at least 1.'
    if raw_unit == 'days' and number > MAX_LEAD_PERIOD_DAYS:
        return None, f'Authority lead period cannot exceed {MAX_LEAD_PERIOD_DAYS} days.'
    if raw_unit == 'months' and number > MAX_LEAD_PERIOD_MONTHS:
        return None, f'Authority lead period cannot exceed {MAX_LEAD_PERIOD_MONTHS} months.'
    return (number, raw_unit), None


def subtract_lead_period(expiry, lead_value, lead_unit=DEFAULT_LEAD_UNIT):
    """Validity expiry date minus the lead period. Accepts a date or YYYY-MM-DD string."""
    d = expiry if isinstance(expiry, date_cls) else parse_date(expiry)
    if d is None or lead_value is None:
        return None
    try:
        amount = int(lead_value)
    except (TypeError, ValueError):
        return None
    unit = (lead_unit or DEFAULT_LEAD_UNIT).strip().lower()
    if unit == 'months':
        return _shift_calendar_months(d, -amount)
    if unit == 'days':
        return d - timedelta(days=amount)
    return None


def recommended_renewal_due_date(expiry, lead_value=None, lead_unit=None):
    """Recommended Renewal Due Date as YYYY-MM-DD, or None when expiry is missing.

    When no lead period is stored, uses DEFAULT_LEAD_PERIOD days so renewals keep the
    historical 90-day recommendation."""
    value = lead_value if lead_value is not None else DEFAULT_LEAD_PERIOD
    unit = lead_unit or DEFAULT_LEAD_UNIT
    due = subtract_lead_period(expiry, value, unit)
    return due.isoformat() if due else None


def _row_get(row, key, default=None):
    if row is None:
        return default
    try:
        if hasattr(row, 'keys') and key not in row.keys():
            return default
        value = row[key]
        return default if value is None else value
    except (KeyError, IndexError, TypeError):
        return default


def lead_period_of(row):
    """(value_or_None, unit) from an approvals row, falling back to the system default unit."""
    unit = _row_get(row, 'authority_lead_unit') or DEFAULT_LEAD_UNIT
    if isinstance(unit, str):
        unit = unit.strip().lower() or DEFAULT_LEAD_UNIT
    if unit not in LEAD_PERIOD_UNITS:
        unit = DEFAULT_LEAD_UNIT
    raw = _row_get(row, 'authority_lead_period')
    if raw is None or raw == '':
        return None, unit
    try:
        return int(raw), unit
    except (TypeError, ValueError):
        return None, unit


def preparation_should_begin(row, today):
    """True when renewal preparation should start: today has reached the renewal due date,
    or (when due is unset) the recommended date from validity expiry minus the lead period.
    Expired certificates always need preparation."""
    status = _row_get(row, 'current_status')
    if status not in RENEWAL_TRACKED_STATUSES:
        return False
    if status == 'Expired':
        return True
    if int(_row_get(row, 'renewal_required', 0) or 0) != 1:
        return False
    due = parse_date(_row_get(row, 'renewal_due_date'))
    if not due:
        lead_value, lead_unit = lead_period_of(row)
        due = parse_date(recommended_renewal_due_date(
            _row_get(row, 'validity_expiry_date'), lead_value, lead_unit))
    if not due:
        return False
    return today >= due


def renewal_watch(row, today, renewal_filed=False):
    """Is this approval's certificate due for renewal? Returns None when it is not, otherwise
    {'expired', 'basis', 'basis_label', 'basis_date', 'days_left'}.

    Only certificates that exist count: an Approved approval that tracks renewal, or an Expired one.
    The date used is the earliest usable one of the renewal due date and the validity expiry date (the
    same date that drives automatic priority escalation; once a renewal is filed its due date has been
    met). An Approved approval is due within RENEWAL_WINDOW_DAYS of that date, or once it has passed;
    an Expired one is always due. Missing or malformed dates are ignored."""
    status = row['current_status']
    if status not in RENEWAL_TRACKED_STATUSES:
        return None
    expired = status == 'Expired'
    if not expired and int(row['renewal_required'] or 0) != 1:
        return None
    candidates = []
    if not (renewal_filed and not expired):
        d = parse_date(row['renewal_due_date'])
        if d:
            candidates.append(('Renewal due date', 'renewal_due_date', d))
    d = parse_date(row['validity_expiry_date'])
    if d:
        candidates.append(('Validity expiry', 'validity_expiry_date', d))
    if expired:
        # An expired certificate is always due; show its validity expiry when there is one.
        candidates.sort(key=lambda c: (c[1] != 'validity_expiry_date', c[2]))
    else:
        candidates.sort(key=lambda c: c[2])
    if not candidates:
        return {'expired': True, 'basis': None, 'basis_label': None, 'basis_date': None, 'days_left': None} if expired else None
    label, field, d = candidates[0]
    days_left = (d - today).days
    if not expired and days_left > RENEWAL_WINDOW_DAYS:
        return None
    return {'expired': expired, 'basis': field, 'basis_label': label, 'basis_date': d.isoformat(), 'days_left': days_left}


def priority_floor(row, today, renewal_filed=False):
    """(priority, reason) the dates call for, or (None, None) when nothing applies."""
    gov = governing_date(row, renewal_filed)
    if not gov:
        return None, None
    label, d = gov
    days = (d - today).days
    iso = d.isoformat()
    if days < 0:
        return 'Critical', f"{label} passed {days_label(days)} ago ({iso})"
    if days <= 7:
        when = 'is today' if days == 0 else f"in {days_label(days)}"
        return 'Critical', f"{label} {when} ({iso})"
    if days <= 15:
        return 'High', f"{label} in {days_label(days)} ({iso})"
    if days <= 30:
        return 'Medium', f"{label} in {days_label(days)} ({iso})"
    return None, None


def base_priority_of(row):
    if row['base_priority'] in _RANK:
        return row['base_priority']
    return row['priority'] if row['priority'] in _RANK else 'Medium'


def renewal_filed_ids(conn):
    placeholders = ','.join('?' * len(RENEWAL_FILED_STATUSES))
    return {r[0] for r in conn.execute(
        f"SELECT DISTINCT approval_id FROM renewals WHERE status IN ({placeholders})", RENEWAL_FILED_STATUSES)}


def _renewal_filed(conn, approval_id):
    placeholders = ','.join('?' * len(RENEWAL_FILED_STATUSES))
    return conn.execute(
        f"SELECT 1 FROM renewals WHERE approval_id = ? AND status IN ({placeholders}) LIMIT 1",
        (approval_id, *RENEWAL_FILED_STATUSES)).fetchone() is not None


AUTO_PRIORITY = 'Auto'           # what a person picks to hand the priority back to the dates
NO_DATE_PRIORITY = 'Low'         # automatic priority when no governing date is within 30 days


def is_manual_priority(row):
    keys = row.keys() if hasattr(row, 'keys') else row
    return 'priority_manual' in keys and int(row['priority_manual'] or 0) == 1


def date_priority(row, today, renewal_filed=False):
    """(priority, reason) the dates alone call for; Low (reason None) when nothing is close."""
    floor, reason = priority_floor(row, today, renewal_filed)
    return (floor, reason) if floor else (NO_DATE_PRIORITY, None)


def _apply_priority(conn, row, today, renewal_filed, notify=True, log=True):
    """Recompute and store one approval's priority. Returns a dict describing what changed.

    Automatic (the default): the priority is what the dates call for (priority_floor), Low when
    no governing date is within 30 days. Manual (a person chose a level): their choice stands,
    higher or lower than the dates. Expedited cases are always Critical.
    log=False (a person just changed the priority themselves) records no automatic-change entry
    and sends no notification."""
    base = base_priority_of(row)
    if int(row['expedited'] or 0):
        effective, reason_out = 'Critical', None
    elif is_manual_priority(row):
        effective, reason_out = base, None
    else:
        effective, reason_out = date_priority(row, today, renewal_filed)
    escalated = reason_out is not None

    old = row['priority']
    changed_priority = effective != old
    if not (changed_priority or row['base_priority'] != base or row['priority_reason'] != reason_out):
        return {'changed': False, 'old': old, 'new': effective, 'escalated': escalated}

    if escalated and (changed_priority or not row['priority_escalated_at']):
        conn.execute("""
            UPDATE approvals SET priority = ?, base_priority = ?, priority_reason = ?,
                   priority_escalated_at = CURRENT_TIMESTAMP WHERE id = ?
        """, (effective, base, reason_out, row['id']))
    elif escalated:
        conn.execute("UPDATE approvals SET priority = ?, base_priority = ?, priority_reason = ? WHERE id = ?",
                     (effective, base, reason_out, row['id']))
    else:
        conn.execute("""
            UPDATE approvals SET priority = ?, base_priority = ?, priority_reason = NULL,
                   priority_escalated_at = NULL WHERE id = ?
        """, (effective, base, row['id']))

    if changed_priority and log:
        if _RANK[effective] > _RANK.get(old, 1):
            log_automated(conn, row, 'PRIORITY_ESCALATED',
                          f"Priority automatically raised from {old} to {effective}: {reason_out or 'escalation rule'}.",
                          old, effective)
            if notify:
                _notify_escalation(conn, row, old, effective, reason_out, today)
        else:
            log_automated(conn, row, 'PRIORITY_REDUCED',
                          f"Priority automatically lowered from {old} to {effective}: "
                          f"{reason_out or 'no deadline is within 30 days'}.",
                          old, effective)
    return {'changed': changed_priority, 'old': old, 'new': effective, 'escalated': escalated}


def _notify_escalation(conn, row, old, new, reason, today):
    gov = governing_date(row, False)
    target = gov[1].isoformat() if gov else today.isoformat()
    users = load_users(conn)
    recipients = approval_recipients(row, users, conn=conn)
    kind = 'URGENT' if new == 'Critical' else 'WARNING'
    create_notifications(
        conn, row['id'], row['project_id'], f"PRIORITY RAISED TO {new.upper()}: {row['approval_code']}",
        f"{row['approval_code']} ({row['approval_type']}) was raised from {old} to {new} priority: {reason}.",
        kind, recipients, today=today, reminder_type='PRIORITY', milestone=new, target_date=target,
        dedupe_key=f"PRIORITY:{new}:{target}")


def recalculate_priority(conn, approval_id, today, log=True):
    """Recompute one approval's priority inside the caller's transaction (after a date, status
    or manual priority change)."""
    row = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if row is None:
        return None
    return _apply_priority(conn, row, today, _renewal_filed(conn, approval_id), notify=log, log=log)


# ----------------------------------------------------------------------------
# Daily maintenance: automatic expiry and priority refresh
# ----------------------------------------------------------------------------
MAINTENANCE_KEY = 'maintenance_date'


def maintenance_done_for(conn, today):
    row = conn.execute("SELECT value FROM system_state WHERE key = ?", (MAINTENANCE_KEY,)).fetchone()
    return bool(row) and row[0] == today.isoformat()


def run_maintenance(conn, today, force=False):
    """Expire lapsed approvals and refresh priorities for `today`. Idempotent: a second run for
    the same date changes nothing. Skipped (returns None) when today's run is already recorded,
    unless force=True. Runs in its own transaction and commits it."""
    if conn.in_transaction:
        conn.commit()
    conn.execute('BEGIN IMMEDIATE')       # serialises concurrent runs
    try:
        if not force and maintenance_done_for(conn, today):
            conn.rollback()
            return None
        result = {'date': today.isoformat(), 'expired': 0, 'priority_changed': 0, 'escalated': 0}

        for row in conn.execute("SELECT * FROM approvals WHERE current_status = 'Approved'").fetchall():
            expiry = parse_date(row['validity_expiry_date'])
            if not expiry or expiry >= today:
                continue
            note = (f"\n[{today.isoformat()} - {SYSTEM_NAME} ({AUTOMATED})]: Status changed from Approved to Expired. "
                    f"Remarks: Validity expired on {expiry.isoformat()}.")
            remarks = ((row['remarks'] or '') + note).strip()
            updated = conn.execute("""
                UPDATE approvals SET current_status = 'Expired', remarks = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND current_status = 'Approved'
            """, (remarks, row['id']))
            if updated.rowcount:
                log_automated(conn, row, 'STATUS_CHANGE',
                              f"Validity expired on {expiry.isoformat()}; status changed automatically from 'Approved' to 'Expired'.",
                              'Approved', 'Expired')
                result['expired'] += 1

        result['expedites_ended'] = end_closed_expedites(conn, today)

        filed = renewal_filed_ids(conn)
        for row in conn.execute("SELECT * FROM approvals").fetchall():
            outcome = _apply_priority(conn, row, today, row['id'] in filed)
            if outcome['changed']:
                result['priority_changed'] += 1
                if outcome['escalated']:
                    result['escalated'] += 1

        conn.execute("INSERT INTO system_state (key, value) VALUES (?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (MAINTENANCE_KEY, today.isoformat()))
        conn.commit()
        return result
    except BaseException:
        conn.rollback()
        raise


# ----------------------------------------------------------------------------
# Regulatory dates
# ----------------------------------------------------------------------------
def date_changes(before, after):
    """[(label, old, new)] for the tracked date fields whose value differs."""
    changes = []
    for field in DATE_FIELDS:
        old, new = before[field], after.get(field, before[field])
        if (old or None) != (new or None):
            changes.append((DATE_LABELS[field], old or 'not set', new or 'not set'))
    return changes


def log_date_changes(conn, approval, after, user_name, user_role, source):
    """One activity entry listing every tracked date that changed, with its old and new value."""
    changes = date_changes(approval, after)
    if not changes:
        return False
    text = '; '.join(f"{label}: {old} -> {new}" for label, old, new in changes)
    log_activity(conn, approval, user_name, user_role, 'DATES_CHANGED', f"Dates changed via {source}. {text}.")
    return True


def verification_map(conn, approvals):
    """{approval_id: {date_type: record}} for dates whose latest verified entry still matches the
    value on the approval. A date edited afterwards without a citation is no longer 'verified'."""
    rows = conn.execute("""
        SELECT v.* FROM verified_deadlines v
        WHERE v.id = (SELECT MAX(w.id) FROM verified_deadlines w
                      WHERE w.approval_id = v.approval_id AND w.date_type = v.date_type)
    """).fetchall()
    latest = {}
    for r in rows:
        latest.setdefault(r['approval_id'], {})[r['date_type']] = r
    out = {}
    for a in approvals:
        entries = {}
        for date_type, record in latest.get(a['id'], {}).items():
            if date_type in REGULATORY_DATE_TYPES and (a[date_type] or None) == record['verified_deadline_date']:
                entries[date_type] = {
                    'verified': True,
                    'statutory_act_reference': record['statutory_act_reference'],
                    'entered_by': record['entered_by'],
                    'entered_date': record['entered_date'],
                    'verified_deadline_date': record['verified_deadline_date'],
                }
        out[a['id']] = entries
    return out
