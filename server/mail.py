"""
SMTP email for CSCD: deadline reminders and immediate submission notices.

Rules
  * Only the seven canonical approvals in catalog.py are emailed.
  * Streams: DUE_DATE (official_deadline on open approvals), VALIDITY_EXPIRY, RENEWAL_DUE.
  * Assigned Legal Executives receive the full schedule: 30, 15, 10, 7, 3, 2 and 1 day(s)
    before, due today (0), plus overdue (PASSED).
  * Legal Managers (location-filtered) receive the critical window: 7, 3, 2 and 1 day(s)
    before, due today (0), plus overdue (PASSED).
  * SUBMISSION: sent immediately after an approval successfully transitions to Submitted
    (after the status transaction commits). Not produced by the deadline scheduler.

Credentials come from the project `.env` file. Set CSCD_DISABLE_EMAIL=yes to skip sending.
Each (person, approval, reminder type, milestone, target date) is stored in email_dispatches
so a successful send is never repeated.
"""
import html
import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from dotenv import load_dotenv

from assignees import list_assignees
from catalog import is_canonical_approval
from notifications import (
    DUE_DATE, LEGAL_MANAGER, PASSED, RENEWAL_DUE, VALIDITY_EXPIRY, app_today, parse_date,
)

log = logging.getLogger('cscd.mail')

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent  # project root (server/ is one level down)
load_dotenv(_ROOT / '.env')


def _ensure_console_logging():
    """Show cscd.mail INFO/WARNING lines in the backend terminal (Flask / CLI)."""
    root = logging.getLogger('cscd')
    if getattr(root, '_cscd_console_configured', False):
        return
    root.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter(
        '[%(asctime)s] %(levelname)s %(name)s: %(message)s', datefmt='%Y-%m-%d %H:%M:%S'))
    root.addHandler(handler)
    # Avoid duplicate lines if a parent logger is later configured.
    root.propagate = False
    root._cscd_console_configured = True


_ensure_console_logging()

# Days before the target date → milestone label stored in email_dispatches.
# Overdue (days_left < 0) is handled separately as PASSED for both roles.
# 0 = due / expires today (DUE_TODAY).
EXEC_SCHEDULE_DAYS = {
    30: '30_DAYS', 15: '15_DAYS', 10: '10_DAYS', 7: '7_DAYS',
    3: '3_DAYS', 2: '2_DAYS', 1: '1_DAY', 0: 'DUE_TODAY',
}
MANAGER_SCHEDULE_DAYS = {
    7: '7_DAYS', 3: '3_DAYS', 2: '2_DAYS', 1: '1_DAY', 0: 'DUE_TODAY',
}
# Shared across official deadline, validity expiry and renewal due.
EXEC_VALIDITY_DAYS = EXEC_SCHEDULE_DAYS
MANAGER_VALIDITY_DAYS = MANAGER_SCHEDULE_DAYS
EXEC_RENEWAL_DAYS = EXEC_SCHEDULE_DAYS
MANAGER_RENEWAL_DAYS = MANAGER_SCHEDULE_DAYS
EXEC_DEADLINE_DAYS = EXEC_SCHEDULE_DAYS
MANAGER_DEADLINE_DAYS = MANAGER_SCHEDULE_DAYS

# Official-deadline emails only while the application is not yet filed (same as in-app).
DUE_DATE_CLOSED_STATUSES = frozenset(('Approved', 'Rejected', 'Expired'))
PRE_SUBMISSION_STATUSES = frozenset(('Draft', 'Documents Pending', 'Ready for Submission'))

# Event-driven: one notice when status becomes Submitted. Distinct from deadline milestones.
SUBMISSION = 'SUBMISSION'
ON_SUBMIT = 'ON_SUBMIT'


def _env(name, default=''):
    return (os.environ.get(name) or default).strip()


def public_app_base_url():
    """Browser origin for deep links in emails. Override with CSCD_PUBLIC_URL."""
    return (_env('CSCD_PUBLIC_URL') or 'http://127.0.0.1:5000').rstrip('/')


def approval_deep_link(approval_id):
    """Open the app directly on this approval (hash route handled by the SPA)."""
    try:
        aid = int(approval_id)
    except (TypeError, ValueError):
        return public_app_base_url() + '/'
    return f"{public_app_base_url()}/#/approval/{aid}"


def mail_configured():
    if _env('CSCD_DISABLE_EMAIL').lower() in ('yes', 'true', '1'):
        return False
    return bool(_env('EMAIL') and _env('PASSWORD'))


def ensure_mail_schema(conn):
    conn.execute("""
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


def _managers(conn, project_id=None):
    """Active Legal Managers with email. When project_id is set, only those assigned to its location."""
    from locations import ensure_location_schema, user_may_receive_for_project
    ensure_location_schema(conn)
    rows = conn.execute(
        "SELECT id, name, email, role FROM users WHERE role = ? AND (active IS NULL OR active = 1) "
        "AND email IS NOT NULL AND TRIM(email) != '' ORDER BY id",
        (LEGAL_MANAGER,))
    people = [dict(r) for r in rows]
    if project_id is None:
        return people
    return [p for p in people if user_may_receive_for_project(conn, p['id'], p['role'], project_id)]


def _authority_code(conn, authority_id):
    if not authority_id:
        return None
    row = conn.execute("SELECT code FROM authorities WHERE id = ?", (authority_id,)).fetchone()
    return row['code'] if row else None


def _is_emailable_approval(conn, row):
    if 'is_custom' in row.keys() and row['is_custom']:
        return True
    code = _authority_code(conn, row['authority_id'])
    if is_canonical_approval(row['approval_type'], code) or is_canonical_approval(row['approval_type']):
        return True
    if code not in ('AAI', 'IRRIGATION', 'SEIAA', 'FIRE', 'HMDA', 'TG_RERA', 'TSPCB'):
        return False
    labels = (
        'height clearance', 'irrigation', 'moef', 'seiaa', 'fire noc', 'building permit',
        'rera', 'consent for establishment', 'consent order for establishment',
    )
    return any(tok in (row['approval_type'] or '').lower() for tok in labels)


def _milestone_for(days_left, schedule):
    """Exact day-offset from the schedule, or PASSED when the target date is already past."""
    if days_left < 0:
        return PASSED
    return schedule.get(days_left)


def _fmt_day(value):
    """DD/MM/YYYY for email body text; accepts date objects or YYYY-MM-DD strings."""
    if value is None or value == '':
        return 'not set'
    if hasattr(value, 'strftime'):
        return value.strftime('%d/%m/%Y')
    parsed = parse_date(value)
    return parsed.strftime('%d/%m/%Y') if parsed else str(value)


def _esc(value):
    return html.escape('' if value is None else str(value), quote=True)


def _alert_meta(days_left, kind):
    """Severity badge + headline fragments for one glance scanning."""
    if days_left < 0:
        ago = abs(days_left)
        ago_label = f'{ago} day ago' if ago == 1 else f'{ago} days ago'
        if kind == VALIDITY_EXPIRY:
            return {
                'level': 'EXPIRED',
                'tone': 'critical',
                'badge_bg': '#e11d48',
                'banner_bg': '#fff1f2',
                'banner_border': '#e11d48',
                'headline': 'Validity expired',
                'timing': ago_label,
                'date_label': 'Expired on',
                'action': 'Open Legal Approvals and start renewal.',
                'subject_verb': 'Validity expired',
            }
        if kind == DUE_DATE:
            return {
                'level': 'OVERDUE',
                'tone': 'critical',
                'badge_bg': '#e11d48',
                'banner_bg': '#fff1f2',
                'banner_border': '#e11d48',
                'headline': 'Deadline has passed',
                'timing': ago_label,
                'date_label': 'Deadline was',
                'action': 'Open Legal Approvals and update this approval.',
                'subject_verb': 'Deadline overdue',
            }
        return {
            'level': 'OVERDUE',
            'tone': 'critical',
            'badge_bg': '#e11d48',
            'banner_bg': '#fff1f2',
            'banner_border': '#e11d48',
            'headline': 'Renewal overdue',
            'timing': ago_label,
            'date_label': 'Renewal was due on',
            'action': 'Open Legal Approvals and file the renewal.',
            'subject_verb': 'Renewal overdue',
        }

    if days_left == 0:
        when = 'today'
        # Urgent / due-today use the same red as overdue so the risk reads at a glance.
        level, tone, badge, soft, border = 'DUE TODAY', 'urgent', '#e11d48', '#fff1f2', '#e11d48'
    else:
        when = 'tomorrow' if days_left == 1 else f'in {days_left} days'
        if days_left <= 3:
            level, tone, badge, soft, border = 'URGENT', 'urgent', '#e11d48', '#fff1f2', '#e11d48'
        elif days_left <= 7:
            level, tone, badge, soft, border = 'DUE SOON', 'watch', '#d97706', '#fffbeb', '#d97706'
        else:
            level, tone, badge, soft, border = 'REMINDER', 'info', '#2563eb', '#eff6ff', '#2563eb'

    # Timing belongs in the subject (inbox) once. The body headline must not repeat it.
    deadline_verb = f'Deadline is {when}' if when in ('today', 'tomorrow') else f'Deadline {when}'
    if kind == VALIDITY_EXPIRY:
        return {
            'level': level, 'tone': tone, 'badge_bg': badge, 'banner_bg': soft, 'banner_border': border,
            'headline': 'Validity expires',
            'timing': when, 'date_label': 'Expires on',
            'action': 'Open Legal Approvals to start renewal.',
            'subject_verb': f'Validity expires {when}',
        }
    if kind == DUE_DATE:
        return {
            'level': level, 'tone': tone, 'badge_bg': badge, 'banner_bg': soft, 'banner_border': border,
            'headline': 'Official deadline',
            'timing': when, 'date_label': 'Deadline',
            'action': 'Open Legal Approvals before the deadline.',
            'subject_verb': deadline_verb,
        }
    return {
        'level': level, 'tone': tone, 'badge_bg': badge, 'banner_bg': soft, 'banner_border': border,
        'headline': 'Renewal due',
        'timing': when, 'date_label': 'Renewal due on',
        'action': 'Open Legal Approvals to file the renewal.',
        'subject_verb': f'Renewal due {when}',
    }


def _role_label(role):
    if role == LEGAL_MANAGER:
        return 'Legal Manager'
    if role == 'Legal Executive':
        return 'Legal Executive'
    return role or 'Team member'


def _inbox_subject(*parts):
    """Short Gmail/Outlook subject. 'Legal Approvals' prefix only; no 'ALERT' or recipient line."""
    return ' · '.join(p for p in parts if p)


def _preheader_html(text):
    """Hidden first line of the HTML so the inbox snippet is not the page chrome."""
    pad = ('&nbsp;&zwnj;' * 40)
    return (
        f'<div style="display:none;font-size:1px;line-height:1px;max-height:0;max-width:0;'
        f'opacity:0;overflow:hidden;color:#fff;">{_esc(text)}{pad}</div>'
    )


def _plain_body(headline, facts, open_url):
    lines = [headline, '']
    lines += [f'{label}: {value}' for label, value in facts]
    lines += ['', f'Open Legal Approvals: {open_url}']
    return '\n'.join(lines)


def _render_html_email(*, preheader, headline, facts, open_url, accent, badge=None, cta='Open Legal Approvals'):
    """Compact card: preheader for the inbox bar, then headline + facts + one button."""
    fact_rows = ''.join(
        f'<tr>'
        f'<td style="padding:6px 0;font-size:12px;color:#64748b;width:34%;vertical-align:top;">{_esc(label)}</td>'
        f'<td style="padding:6px 0;font-size:13px;color:#0f172a;font-weight:600;vertical-align:top;">{_esc(value)}</td>'
        f'</tr>'
        for label, value in facts
    )
    badge_html = ''
    if badge:
        badge_html = (
            f'<div style="display:inline-block;padding:2px 8px;border-radius:999px;'
            f'background:{accent};color:#ffffff;font-size:10px;font-weight:700;'
            f'letter-spacing:0.06em;margin-bottom:8px;">{_esc(badge)}</div>'
        )
    return f"""\
<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:#f4f6f8;font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0f172a;">
  {_preheader_html(preheader)}
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f4f6f8;padding:20px 12px;">
    <tr><td align="center">
      <table role="presentation" width="480" cellspacing="0" cellpadding="0"
             style="max-width:480px;width:100%;background:#ffffff;border-radius:12px;
                    border:1px solid #e2e8f0;">
        <tr>
          <td style="padding:14px 22px 0 22px;font-size:11px;letter-spacing:0.14em;
                     text-transform:uppercase;color:#94a3b8;font-weight:700;">Legal Approvals</td>
        </tr>
        <tr>
          <td style="padding:8px 22px 14px 22px;border-left:4px solid {accent};">
            {badge_html}
            <div style="font-size:18px;line-height:1.3;font-weight:700;color:#0f172a;">
              {_esc(headline)}
            </div>
          </td>
        </tr>
        <tr>
          <td style="padding:0 22px 8px 22px;">
            <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
              {fact_rows}
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:8px 22px 20px 22px;">
            <a href="{_esc(open_url)}"
               style="display:inline-block;padding:10px 16px;font-size:13px;font-weight:700;
                      color:#ffffff;text-decoration:none;border-radius:8px;background:{accent};">
              {_esc(cta)}
            </a>
          </td>
        </tr>
      </table>
      <div style="padding:12px 8px 0;font-size:11px;color:#94a3b8;">My Home Group</div>
    </td></tr>
  </table>
</body>
</html>
"""


def _compose_alert(row, target, days_left, kind, *, recipient_name, recipient_role):
    """Personalized plain-text + HTML alert for one recipient."""
    meta = _alert_meta(days_left, kind)
    code = row['approval_code'] or ''
    project = row['project_name'] or 'project'
    approval_type = row['approval_type'] or 'Approval'
    authority = row['authority_name'] or 'Authority'
    target_s = _fmt_day(target)
    open_url = approval_deep_link(row['id'])

    subject = _inbox_subject('Legal Approvals', meta['subject_verb'], project)
    preheader = ' · '.join(p for p in (code, authority, f"{meta['date_label']} {target_s}") if p)

    facts = [
        ('Project', project),
        ('Approval', approval_type),
        ('Authority', authority),
        (meta['date_label'], target_s),
    ]
    if kind == RENEWAL_DUE and row['validity_expiry_date']:
        facts.append(('Validity expiry', _fmt_day(row['validity_expiry_date'])))

    text_body = _plain_body(meta['headline'], facts, open_url)
    html_body = _render_html_email(
        preheader=preheader, headline=meta['headline'], facts=facts,
        open_url=open_url, accent=meta['badge_bg'], badge=meta['level'])
    return subject, text_body, html_body


def _append_planned(planned, *, row, target, days_left, kind, exec_days, mgr_days, assignees, managers):
    exec_milestone = _milestone_for(days_left, exec_days)
    mgr_milestone = _milestone_for(days_left, mgr_days)
    if not exec_milestone and not mgr_milestone:
        return

    def _add(person, milestone):
        subject, body, html_body = _compose_alert(
            row, target, days_left, kind,
            recipient_name=person.get('name'), recipient_role=person.get('role'))
        planned.append({
            'recipient_user_id': person['id'], 'recipient_email': person['email'],
            'recipient_role': person['role'], 'recipient_name': person['name'],
            'approval_id': row['id'], 'approval_code': row['approval_code'],
            'reminder_type': kind, 'milestone': milestone,
            'target_date': target.isoformat(),
            'subject': subject, 'body': body, 'html_body': html_body,
            'greeting_name': person['name'],
        })

    if exec_milestone:
        for person in assignees:
            _add(person, exec_milestone)
    if mgr_milestone:
        for person in managers:
            _add(person, mgr_milestone)


def plan_deadline_emails(conn, today):
    """Official-deadline, validity-expiry and renewal-due emails for today (before de-dupe / send)."""
    from assignees import ensure_assignee_schema
    from locations import ensure_location_schema
    ensure_assignee_schema(conn)
    ensure_location_schema(conn)

    rows = conn.execute("""
        SELECT a.id, a.approval_code, a.approval_type, a.authority_name, a.authority_id,
               a.project_id, a.current_status, a.official_deadline, a.validity_expiry_date,
               a.renewal_due_date, a.renewal_required,
               p.name AS project_name, p.location_id AS project_location_id
        FROM approvals a JOIN projects p ON p.id = a.project_id
        WHERE a.current_status NOT IN ('Rejected')
          AND (
            (a.validity_expiry_date IS NOT NULL AND TRIM(a.validity_expiry_date) != '')
            OR (a.renewal_due_date IS NOT NULL AND TRIM(a.renewal_due_date) != '')
            OR (a.official_deadline IS NOT NULL AND TRIM(a.official_deadline) != ''
                AND a.current_status NOT IN ('Approved', 'Expired'))
          )
        ORDER BY a.id
    """).fetchall()

    planned = []

    for row in rows:
        if not _is_emailable_approval(conn, row):
            continue

        # Managers and assignees alike must hold the project's location.
        managers = _managers(conn, project_id=row['project_id'])
        assignees = _assignees_in_location(conn, row)

        if row['current_status'] in PRE_SUBMISSION_STATUSES:
            deadline = parse_date(row['official_deadline'])
            if deadline is not None:
                _append_planned(
                    planned, row=row, target=deadline, days_left=(deadline - today).days,
                    kind=DUE_DATE, exec_days=EXEC_DEADLINE_DAYS, mgr_days=MANAGER_DEADLINE_DAYS,
                    assignees=assignees, managers=managers)

        validity = parse_date(row['validity_expiry_date'])
        if validity is not None:
            _append_planned(
                planned, row=row, target=validity, days_left=(validity - today).days,
                kind=VALIDITY_EXPIRY, exec_days=EXEC_VALIDITY_DAYS, mgr_days=MANAGER_VALIDITY_DAYS,
                assignees=assignees, managers=managers)

        # Renewal due: when a due date is set (typically with renewal_required), same schedule.
        renewal = parse_date(row['renewal_due_date'])
        if renewal is not None:
            # Email whenever renewal_due_date is set (Rejected already excluded above).
            _append_planned(
                planned, row=row, target=renewal, days_left=(renewal - today).days,
                kind=RENEWAL_DUE, exec_days=EXEC_RENEWAL_DAYS, mgr_days=MANAGER_RENEWAL_DAYS,
                assignees=assignees, managers=managers)

    return planned


def _assignees_in_location(conn, row):
    """Active assignees with an email who hold the approval's project location."""
    from locations import user_may_receive_for_project
    return [
        p for p in list_assignees(conn, row['id'])
        if (p.get('email') or '').strip() and (p.get('active') in (1, None, True))
        and user_may_receive_for_project(conn, p['id'], p.get('role'), row['project_id'])
    ]


def _recipients_for_approval(conn, row):
    """Location-filtered assignees plus Legal Managers; de-duplicated by user id."""
    managers = _managers(conn, project_id=row['project_id'])
    assignees = _assignees_in_location(conn, row)
    seen = set()
    people = []
    for person in assignees + managers:
        uid = person['id']
        if uid in seen:
            continue
        email = (person.get('email') or '').strip()
        if not email:
            continue
        seen.add(uid)
        people.append({**person, 'email': email})
    return people


def _load_approval_for_mail(conn, approval_id):
    return conn.execute("""
        SELECT a.id, a.approval_code, a.approval_type, a.authority_name, a.authority_id,
               a.project_id, a.current_status, a.submission_date,
               p.name AS project_name, p.location_id AS project_location_id
        FROM approvals a JOIN projects p ON p.id = a.project_id
        WHERE a.id = ?
    """, (approval_id,)).fetchone()


def _compose_submission_alert(row, submitted_on, *, recipient_name, recipient_role):
    """Personalized notice that this approval has been filed with the authority."""
    code = row['approval_code'] or ''
    project = row['project_name'] or 'project'
    approval_type = row['approval_type'] or 'Approval'
    authority = row['authority_name'] or 'Authority'
    submitted_s = _fmt_day(submitted_on)
    open_url = approval_deep_link(row['id'])
    headline = 'Submitted'

    subject = _inbox_subject('Legal Approvals', 'Submitted', project)
    preheader = ' · '.join(p for p in (code, authority, f'Filed {submitted_s}') if p)
    facts = [
        ('Project', project),
        ('Approval', approval_type),
        ('Authority', authority),
        ('Submitted on', submitted_s),
    ]
    text_body = _plain_body(headline, facts, open_url)
    html_body = _render_html_email(
        preheader=preheader, headline=headline, facts=facts,
        open_url=open_url, accent='#2563eb', badge='SUBMITTED')
    return subject, text_body, html_body


def plan_submission_emails(conn, approval_id):
    """Recipients for a Submitted notice. Empty when the approval is not Submitted or not emailable.

    Does not consult deadline schedules. Assignees always receive the mail; Legal Managers
    follow the same location filter as deadline reminders.
    """
    from assignees import ensure_assignee_schema
    from locations import ensure_location_schema
    ensure_assignee_schema(conn)
    ensure_location_schema(conn)

    row = _load_approval_for_mail(conn, approval_id)
    if row is None:
        return []
    if (row['current_status'] or '') != 'Submitted':
        return []
    if not _is_emailable_approval(conn, row):
        return []

    submitted = parse_date(row['submission_date']) or app_today()
    planned = []
    for person in _recipients_for_approval(conn, row):
        subject, body, html_body = _compose_submission_alert(
            row, submitted,
            recipient_name=person.get('name'), recipient_role=person.get('role'))
        planned.append({
            'recipient_user_id': person['id'], 'recipient_email': person['email'],
            'recipient_role': person['role'], 'recipient_name': person['name'],
            'approval_id': row['id'], 'approval_code': row['approval_code'],
            'reminder_type': SUBMISSION, 'milestone': ON_SUBMIT,
            'target_date': submitted.isoformat(),
            'subject': subject, 'body': body, 'html_body': html_body,
            'greeting_name': person['name'],
            'project_name': row['project_name'],
            'approval_type': row['approval_type'],
            'authority_name': row['authority_name'],
            'submission_date': submitted.isoformat(),
        })
    return planned


def notify_submission(conn, approval_id, dry_run=False, trigger='status-change'):
    """Send (or dry-run) the Submitted notice for one approval. Does not send deadline mail."""
    from datetime import datetime
    ensure_mail_schema(conn)
    planned = plan_submission_emails(conn, approval_id)
    result = {'run_date': app_today().isoformat(), 'sent': 0, 'failed': 0, 'skipped': 0,
              'planned': len(planned), 'disabled': not mail_configured(),
              'emails': [], 'dry_run': dry_run, 'trigger': trigger,
              'approval_id': approval_id, 'kind': SUBMISSION}

    if dry_run:
        for item in planned:
            if _already_sent(conn, item):
                result['skipped'] += 1
                result['emails'].append({**item, 'status': 'already_sent'})
            else:
                result['sent'] += 1
                status = 'dry_run_disabled' if result['disabled'] else 'dry_run'
                result['emails'].append({**item, 'status': status})
        return result

    if result['disabled']:
        log.info(
            'Submission email skipped for approval %s (CSCD_DISABLE_EMAIL or missing EMAIL/PASSWORD).',
            approval_id)
        return result

    log.info(
        'Submission email run (%s) for approval %s: %d planned recipient(s).',
        trigger, approval_id, len(planned))
    sent_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    for item in planned:
        if _already_sent(conn, item):
            result['skipped'] += 1
            log.info(
                'Mail skipped (already sent): %s — %s [%s / %s] target %s',
                item['recipient_email'], item.get('approval_code') or item['approval_id'],
                item['reminder_type'], item['milestone'], item['target_date'])
            continue
        error = send_email(item['recipient_email'], item['subject'], item['body'],
                           receiver_name=item.get('greeting_name'),
                           html_body=item.get('html_body'))
        if error:
            _record(conn, item, 'failed', error, sent_at)
            result['failed'] += 1
            result['emails'].append({**item, 'status': 'failed', 'error': error})
        else:
            _record(conn, item, 'sent', None, sent_at)
            result['sent'] += 1
            result['emails'].append({**item, 'status': 'sent'})
            log.info(
                'Submission mail recorded: %s — %s [%s / %s] target %s',
                item['recipient_email'], item.get('approval_code') or item['approval_id'],
                item['reminder_type'], item['milestone'], item['target_date'])
        try:
            conn.commit()
        except Exception:
            log.exception('Could not commit submission email_dispatches for %s', item['recipient_email'])
    log.info(
        'Submission email run finished (%s) for approval %s: %d sent, %d failed, %d skipped.',
        trigger, approval_id, result['sent'], result['failed'], result['skipped'])
    return result


def notify_submission_after_commit(approval_id):
    """Open a fresh connection and send the Submitted notice. Failures never undo the status."""
    from database import get_db_connection
    try:
        conn = get_db_connection()
        try:
            notify_submission(conn, approval_id)
            conn.commit()
        finally:
            conn.close()
    except Exception:
        log.exception(
            'Submission email failed for approval %s (status already saved)', approval_id)


def send_email(receiver_email, subject, body, *, receiver_name=None, html_body=None):
    """Send plain text, or multipart HTML+text when html_body is provided."""
    _ensure_console_logging()
    sender = _env('EMAIL')
    password = _env('PASSWORD')
    host = _env('SMTP_HOST', 'smtp.gmail.com')
    try:
        port = int(_env('SMTP_PORT', '587') or '587')
    except ValueError:
        error = f'Invalid SMTP_PORT {_env("SMTP_PORT")!r}'
        log.warning('Mail not sent to %s (%s): %s', receiver_email or '(none)', subject, error)
        return error
    if not sender or not password:
        error = 'EMAIL or PASSWORD is not set in the environment / .env file'
        log.warning('Mail not sent to %s (%s): %s', receiver_email or '(none)', subject, error)
        return error
    if not receiver_email:
        error = 'No recipient email address'
        log.warning('Mail not sent (%s): %s', subject, error)
        return error

    text = body or ''
    # Alert bodies already name the recipient; verification mail still gets a greeting here.
    if (receiver_name and html_body is None
            and not text.lstrip().lower().startswith(('hi ', 'to:'))):
        text = f"Hi {receiver_name},\n\n{text}"

    if html_body:
        message = MIMEMultipart('alternative')
        message.attach(MIMEText(text, 'plain', 'utf-8'))
        message.attach(MIMEText(html_body, 'html', 'utf-8'))
    else:
        message = MIMEText(text, 'plain', 'utf-8')
    message['Subject'] = subject
    message['From'] = sender
    message['To'] = receiver_email
    who = receiver_name or receiver_email
    log.info('Sending mail to %s <%s> — %s', who, receiver_email, subject)
    try:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.starttls()
            server.login(sender, password)
            server.send_message(message)
    except Exception as exc:
        log.warning('Mail FAILED to %s <%s> — %s: %s', who, receiver_email, subject, exc)
        return str(exc)
    log.info('Mail SENT to %s <%s> — %s', who, receiver_email, subject)
    return None


def _already_sent(conn, item):
    return conn.execute(
        "SELECT 1 FROM email_dispatches WHERE recipient_user_id = ? AND approval_id = ? "
        "AND reminder_type = ? AND milestone = ? AND target_date = ? AND status = 'sent'",
        (item['recipient_user_id'], item['approval_id'], item['reminder_type'],
         item['milestone'], item['target_date'])).fetchone() is not None


def _record(conn, item, status, error, sent_at):
    conn.execute("""
        INSERT INTO email_dispatches
            (recipient_user_id, recipient_email, recipient_role, approval_id, reminder_type,
             milestone, target_date, subject, status, error, sent_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(recipient_user_id, approval_id, reminder_type, milestone, target_date)
        DO UPDATE SET
            recipient_email = excluded.recipient_email,
            recipient_role = excluded.recipient_role,
            subject = excluded.subject,
            status = excluded.status,
            error = excluded.error,
            sent_at = excluded.sent_at
        WHERE email_dispatches.status != 'sent'
    """, (item['recipient_user_id'], item['recipient_email'], item['recipient_role'],
          item['approval_id'], item['reminder_type'], item['milestone'], item['target_date'],
          item['subject'], status, error, sent_at))


def send_deadline_emails(conn, today=None, trigger='scheduler', dry_run=False):
    from datetime import datetime
    ensure_mail_schema(conn)
    today = today or app_today()
    planned = plan_deadline_emails(conn, today)
    result = {'run_date': today.isoformat(), 'sent': 0, 'failed': 0, 'skipped': 0,
              'planned': len(planned), 'disabled': not mail_configured(),
              'emails': [], 'dry_run': dry_run, 'trigger': trigger}

    # Dry-run: list every planned recipient without sending or writing email_dispatches.
    # Still list them when SMTP is disabled so operators can see who would be emailed.
    if dry_run:
        for item in planned:
            if _already_sent(conn, item):
                result['skipped'] += 1
                result['emails'].append({**item, 'status': 'already_sent'})
            else:
                result['sent'] += 1
                status = 'dry_run_disabled' if result['disabled'] else 'dry_run'
                result['emails'].append({**item, 'status': status})
        return result

    if result['disabled']:
        log.info('Validity / renewal emails skipped (CSCD_DISABLE_EMAIL or missing EMAIL/PASSWORD).')
        return result

    log.info(
        'Deadline email run (%s) for %s: %d planned recipient(s).',
        trigger, today.isoformat(), len(planned))
    sent_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    for item in planned:
        if _already_sent(conn, item):
            result['skipped'] += 1
            log.info(
                'Mail skipped (already sent): %s — %s [%s / %s] target %s',
                item['recipient_email'], item.get('approval_code') or item['approval_id'],
                item['reminder_type'], item['milestone'], item['target_date'])
            continue
        # SMTP is slow; do not hold a write transaction across the network call.
        error = send_email(item['recipient_email'], item['subject'], item['body'],
                           receiver_name=item.get('greeting_name'),
                           html_body=item.get('html_body'))
        if error:
            _record(conn, item, 'failed', error, sent_at)
            result['failed'] += 1
            result['emails'].append({**item, 'status': 'failed', 'error': error})
        else:
            _record(conn, item, 'sent', None, sent_at)
            result['sent'] += 1
            result['emails'].append({**item, 'status': 'sent'})
            log.info(
                'Deadline mail recorded: %s — %s [%s / %s] target %s',
                item['recipient_email'], item.get('approval_code') or item['approval_id'],
                item['reminder_type'], item['milestone'], item['target_date'])
        try:
            conn.commit()
        except Exception:
            log.exception('Could not commit email_dispatches after send to %s', item['recipient_email'])
    log.info(
        'Deadline email run finished (%s): %d sent, %d failed, %d skipped.',
        trigger, result['sent'], result['failed'], result['skipped'])
    return result
