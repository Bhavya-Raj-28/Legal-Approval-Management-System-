"""
Grounded product / how-to help for the CSCD AI Legal Workflow Assistant.

Content is derived from the live UI labels (client/static/js/app.js), workflow rules
(server/workflow.py), and ACCESS_RULES (server/auth.py). Nothing here invents screens,
buttons, statuses, or permissions that the application does not expose.

Answers are role-filtered: Legal Executives never receive Manager-only steps as if they
can perform them. The assistant remains read-only — help explains where to click; it
never mutates records.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

from auth import EXECUTIVE, MANAGER
from workflow import (
    CLOSED_STATUSES,
    OPEN_STATUSES,
    PRIVILEGED_TRANSITIONS,
    REMARKS_REQUIRED,
    STATUSES,
    TRANSITIONS,
)

# Screen deep-links match client hash navigation in app.js (routeHashFor / APP_NAV_TABS).
SCREEN = {
    'overview': ('Overview', '#/overview'),
    'projects': ('Projects', '#/projects'),
    'all-approvals': ('All Approvals', '#/all-approvals'),
    'my-approvals': ('My Assigned', '#/my-approvals'),
    'documents': ('Documents', '#/documents'),
    'deadlines': ('Deadlines & Renewals', '#/deadlines'),
    'reports': ('Reports', '#/reports'),
    'notifications': ('Notifications', '#/notifications'),
    'audit': ('Audit History', '#/audit'),
    'users-settings': ('Users & Settings', '#/users-settings'),
}


def _screen_name(tab_id: str) -> str:
    """Human screen label only (no raw hash)."""
    return f"**{SCREEN[tab_id][0]}**"


def _link(tab_id: str) -> str:
    """Screen name with optional deep-link for clickable chat hashes."""
    label, href = SCREEN[tab_id]
    return f"**{label}** (`{href}`)"


def _go_to(tab_id: str, *, detail: str = '') -> str:
    """Friendly 'go to this page' line used in how-to steps."""
    label, href = SCREEN[tab_id]
    base = f"Go to **{label}** in the left sidebar (`{href}`)"
    if detail:
        return f"{base} — {detail}"
    return f"{base}."


def _is_manager(user: Mapping[str, Any]) -> bool:
    return (user.get('role') or '') == MANAGER


def _is_executive(user: Mapping[str, Any]) -> bool:
    return (user.get('role') or '') == EXECUTIVE


def _status_flow_lines() -> list[str]:
    """Allowed moves from workflow.TRANSITIONS (authoritative — not docs)."""
    lines = []
    for status in STATUSES:
        nxt = list(TRANSITIONS.get(status, ()))
        extra = list(PRIVILEGED_TRANSITIONS.get(status, ()))
        if not nxt and not extra:
            lines.append(f"- **{status}** → (no direct status change; renewals reopen Expired)")
            continue
        parts = [f"**{s}**" for s in nxt]
        if extra:
            parts.append(f"**{extra[0]}** (Legal Manager only)" if len(extra) == 1
                         else ', '.join(f"**{s}**" for s in extra) + ' (Legal Manager only)')
        lines.append(f"- **{status}** → {', '.join(parts)}")
    return lines


# ---------------------------------------------------------------------------
# Topic catalogue — keywords match informal / slang / typo-tolerant asks
# ---------------------------------------------------------------------------

HelpTopic = dict[str, Any]


def _topics() -> list[HelpTopic]:
    """Build topics once per call (cheap; keeps transition text always in sync)."""
    flow = '\n'.join(_status_flow_lines())
    open_list = ', '.join(OPEN_STATUSES)
    closed_list = ', '.join(CLOSED_STATUSES)
    remarks = ', '.join(REMARKS_REQUIRED)

    return [
        {
            'id': 'what-is-cscd',
            'title': 'What this app is for',
            'keywords': (
                'what is cscd', 'what does cscd', 'purpose', 'about cscd', 'what is this app',
                'legal workflow', 'statutory clearance', 'what can i do here', 'help',
            ),
            'roles': ('all',),
            'screens': ('overview',),
            'steps_for': lambda user: [
                "The Legal Approval Management System tracks **statutory clearances** "
                "for My Home Group projects — NOCs, permits, RERA, and related filings.",
                "You work through a status lifecycle on each approval, attach documents, "
                "watch deadlines and renewals, and get reminders in-app (and by email when configured).",
                f"Start on {_link('overview')} for open / overdue / upcoming clearances.",
                f"Your role is **{user.get('role') or 'signed-in user'}** — what you can change "
                "is enforced on the server, not only by hidden buttons.",
            ],
        },
        {
            'id': 'navigation',
            'title': 'Where things live in the sidebar',
            'keywords': (
                'where is', 'where do i', 'navigation', 'sidebar', 'menu', 'which screen',
                'which page', 'where to find', 'how do i open', 'tabs',
            ),
            'roles': ('all',),
            'screens': ('overview', 'projects', 'documents', 'deadlines', 'notifications'),
            'steps_for': lambda user: _navigation_steps(user),
        },
        {
            'id': 'roles',
            'title': 'Roles and permissions',
            'keywords': (
                'role', 'roles', 'permission', 'permissions', 'who can', 'can i',
                'legal manager', 'legal executive', 'access', 'rbac', 'allowed to',
            ),
            'roles': ('all',),
            'screens': ('users-settings',),
            'steps_for': lambda user: _roles_steps(user),
        },
        {
            'id': 'add-approval',
            'title': 'Add an approval',
            'opener': 'Sure — here’s how to add an approval:',
            'keywords': (
                'add approval', 'new approval', 'create approval', 'register approval',
                'how to add approval', 'add an approval',
            ),
            'roles': ('all',),
            'screens': ('projects', 'all-approvals', 'my-approvals'),
            'steps_for': lambda user: [
                "From most pages, click **Add approval** in the top bar "
                "(on a project profile, the same button is scoped to that project).",
                "Choose the project, authority / approval type, and the other details on the form.",
                "Save it — both Legal Managers and Legal Executives can create approvals.",
                "Find it afterwards under "
                + (_screen_name('all-approvals') if _is_manager(user) else _screen_name('my-approvals'))
                + ", or open the project from "
                + _screen_name('projects')
                + ".",
            ],
        },
        {
            'id': 'assign',
            'title': 'Assign or reassign an approval',
            'opener': 'Here’s how assignment works:',
            'keywords': (
                'assign', 'reassign', 'assignment', 'give to executive', 'change assignee',
                'who should handle', 'allocate',
            ),
            'roles': ('all',),
            'screens': ('all-approvals',),
            'steps_for': lambda user: _assign_steps(user),
        },
        {
            'id': 'change-status',
            'title': 'Change approval status',
            'opener': 'Here’s how status changes work — and what can block a submit:',
            'keywords': (
                'change status', 'update status', 'move status', 'status change',
                'mark as', 'how to submit', 'submit approval', 'submit an approval',
                'why can\'t i submit', 'why cannot i submit', 'cannot submit',
                'cant submit', "can't submit", 'blocked', 'blocker',
                'ready for submission', 'internal review', 'sign off', 'sign-off',
                'review approved',
            ),
            'roles': ('all',),
            'screens': ('all-approvals', 'my-approvals', 'projects'),
            'steps_for': lambda user: _status_steps(user, flow, remarks),
        },
        {
            'id': 'lifecycle',
            'title': 'Approval status lifecycle',
            'keywords': (
                'lifecycle', 'workflow stages', 'status flow', 'nine statuses',
                'what statuses', 'pipeline', 'chevron', 'stages',
            ),
            'roles': ('all',),
            'screens': ('overview',),
            'steps_for': lambda user: [
                f"The app uses these statuses: {', '.join(f'**{s}**' for s in STATUSES)}.",
                f"Open (still in progress): {open_list}.",
                f"Closed: {closed_list}.",
                "Allowed moves (from the live workflow rules):",
                flow,
                "Open an approval drawer to see the coloured pipeline tracker for that record.",
            ],
        },
        {
            'id': 'upload-document',
            'title': 'Upload or verify documents',
            'keywords': (
                'upload document', 'upload doc', 'add document', 'attach', 'upload file',
                'verify document', 'document preview', 'how to upload',
            ),
            'roles': ('all',),
            'screens': ('documents', 'projects'),
            'steps_for': lambda user: _document_steps(user),
        },
        {
            'id': 'deadlines',
            'title': 'Deadlines and verified dates',
            'keywords': (
                'deadline', 'deadlines', 'official deadline', 'verified date',
                'record verified', 'statutory date', 'how to record deadline',
                'where are deadlines',
            ),
            'roles': ('all',),
            'screens': ('deadlines',),
            'steps_for': lambda user: _deadline_steps(user),
        },
        {
            'id': 'expedite',
            'title': 'Expedite requests',
            'keywords': (
                'expedite', 'expedite request', 'fast track', 'critical priority',
                'rush', 'speed up',
            ),
            'roles': ('all',),
            'screens': ('deadlines',),
            'steps_for': lambda user: _expedite_steps(user),
        },
        {
            'id': 'renewal',
            'title': 'Renewals and validity',
            'keywords': (
                'renewal', 'renew', 'file renewal', 'validity', 'expiry', 'expired certificate',
                'manage renewal',
            ),
            'roles': ('all',),
            'screens': ('deadlines',),
            'steps_for': lambda user: _renewal_steps(user),
        },
        {
            'id': 'projects',
            'title': 'Create or open a project',
            'opener': 'Here’s how to work with projects:',
            'keywords': (
                'new project', 'create project', 'create new project', 'create a project',
                'add project', 'add a project', 'register project', 'register a project',
                'edit project', 'project cover', 'project profile', 'project directory',
            ),
            'roles': ('all',),
            'screens': ('projects',),
            'steps_for': lambda user: _project_steps(user),
        },
        {
            'id': 'notifications',
            'title': 'Notifications and reminders',
            'keywords': (
                'notification', 'notifications', 'bell', 'reminder', 'email alert',
                'run check', 'mark as read',
            ),
            'roles': ('all',),
            'screens': ('notifications',),
            'steps_for': lambda user: _notification_steps(user),
        },
        {
            'id': 'reports',
            'title': 'Reports and CSV export',
            'keywords': (
                'report', 'reports', 'csv', 'export', 'workload report', 'download report',
            ),
            'roles': ('all',),
            'screens': ('reports',),
            'steps_for': lambda user: [
                f"Open {_link('reports')} — Legal Managers may view reports and download CSV.",
                "Pick a ready-made report (project-wise status, authority speed, pending/overdue, "
                "employee workload, expiries & renewals, completion history).",
                "Use the CSV export control on the report for a downloadable file.",
            ],
        },
        {
            'id': 'users-settings',
            'title': 'Users & Settings',
            'keywords': (
                'add user', 'manage users', 'reset password', 'deactivate', 'unlock',
                'location assignment', 'users and settings', 'roles and permissions',
            ),
            'roles': ('all',),
            'screens': ('users-settings',),
            'steps_for': lambda user: _users_steps(user),
        },
        {
            'id': 'audit',
            'title': 'Audit History',
            'keywords': (
                'audit', 'audit history', 'activity log', 'who changed', 'trail',
            ),
            'roles': ('all',),
            'screens': ('audit',),
            'steps_for': lambda user: (
                [
                    f"Open {_link('audit')} for the full history (including sign-in and user events).",
                    "You can export the audit history from that screen.",
                ] if _is_manager(user) else [
                    "**Audit History** is Legal Manager only — it does not appear in your sidebar.",
                    "On an approval you can still see that record’s activity in its drawer / project timeline.",
                ]
            ),
        },
        {
            'id': 'assistant',
            'title': 'What this assistant can do',
            'keywords': (
                'what can you do', 'what do you do', 'assistant', 'chatbot', 'ai assistant',
                'can you change', 'can you update', 'can you assign',
            ),
            'roles': ('all',),
            'screens': ('overview',),
            'steps_for': lambda user: [
                "I explain **how to use the app** (screens, buttons, roles, workflow) and answer "
                "questions about **records you are allowed to see**.",
                "I never change status, assign people, upload files, or edit projects — use the "
                "normal buttons for that.",
                "Ask in plain English (typos and slang are fine). Follow up with **yes** or "
                "**list them** when I offer a short count.",
                "Approval codes like **LGL-2026-001** in my answers are clickable and open that record.",
                f"Screen links look like {_link('deadlines')} — paste or open that hash in the app.",
            ],
        },
    ]


def _navigation_steps(user: Mapping[str, Any]) -> list[str]:
    steps = [
        f"{_link('overview')} — dashboard of open, overdue and upcoming clearances.",
        f"{_link('projects')} — project directory; open a card for the project profile.",
    ]
    if _is_manager(user):
        steps.append(f"{_link('all-approvals')} — every approval you can browse org-wide.")
    if _is_executive(user):
        steps.append(f"{_link('my-approvals')} — approvals assigned to you.")
    steps.extend([
        f"{_link('documents')} — document repository (preview / download).",
        f"{_link('deadlines')} — official dates, expedite queue, renewals.",
        f"{_link('notifications')} — full inbox (the bell is the quick view).",
    ])
    if _is_manager(user):
        steps.append(f"{_link('reports')} — analytical tables + CSV.")
        steps.append(f"{_link('audit')} — full audit history.")
        steps.append(f"{_link('users-settings')} — people, locations, Roles & Permissions.")
        steps.append("You only see the location chosen at sign-up (shown in the header); it cannot be switched.")
    return steps


def _roles_steps(user: Mapping[str, Any]) -> list[str]:
    steps = [
        "The app has two roles: **Legal Manager** and **Legal Executive**.",
        "**Legal Manager** — register/edit projects, assign/reassign, internal review sign-off, "
        "verify documents, record verified regulatory dates, decide expedites, manage users, "
        "run reminder checks, view/export reports and audit history, and all case work.",
        "**Legal Executive** — create approvals; update status/priority, upload documents, "
        "request expedite, and run renewals **only on approvals assigned to them**. "
        "Cannot register projects, reassign, sign off internal review, verify documents, "
        "manage users, open Reports, or open Audit History.",
        "The UI hides some controls for convenience; the **server** enforces permissions.",
    ]
    if _is_manager(user):
        steps.append(
            f"See the live matrix under {_link('users-settings')} → **Roles & Permissions**."
        )
    else:
        steps.append(
            "You are signed in as a **Legal Executive** — ask me about a specific action "
            "(e.g. submit, renew, expedite) and I will say whether it needs assignment or a Manager."
        )
    return steps


def _assign_steps(user: Mapping[str, Any]) -> list[str]:
    if _is_manager(user):
        return [
            _go_to('all-approvals', detail="or open a project from **Projects** and pick an approval."),
            "On the row, click **Assign** — or open the approval and use **Reassign** in the drawer.",
            "Pick the Legal Executive(s). You can assign more than one person.",
            "They’ll then be able to update that approval, upload docs, request expedite, and run renewals on it.",
        ]
    return [
        "Assigning work is a **Legal Manager** action — you won’t see **Assign** / **Reassign** on your screen.",
        _go_to('my-approvals', detail="that’s where work already assigned to you shows up."),
        "If something’s missing, ask a Legal Manager to assign it to you.",
    ]


def _status_steps(user: Mapping[str, Any], flow: str, remarks: str) -> list[str]:
    steps = [
        "Open the approval from **Projects**, "
        + (_screen_name('all-approvals') if _is_manager(user) else _screen_name('my-approvals'))
        + ", or from a notification.",
        "Click **Status** on the list row, or open the drawer and choose **Change status**.",
        "Pick the next status the form offers — the app only allows valid moves.",
        "Before **Ready for Submission**, attach at least one document.",
        "Before **Submitted**, a Legal Manager must set internal review to **Review Approved**.",
        f"Remarks are required for {remarks} (and when reopening Rejected → Draft).",
        "Before **Approved**, enter the authority reference number "
        "(and a validity expiry date if renewal is tracked).",
    ]
    if _is_executive(user):
        steps.append("You can change status only on approvals **assigned to you**.")
        steps.append("Reopening **Rejected → Draft** and review sign-off are Legal Manager only.")
    else:
        steps.append(
            "As a Legal Manager you can change any approval, reopen Rejected → Draft, "
            "and set **Review Approved**."
        )
    steps.append("Allowed moves from each status:")
    steps.extend(flow.split('\n') if isinstance(flow, str) else [flow])
    return steps


def _document_steps(user: Mapping[str, Any]) -> list[str]:
    steps = [
        "Use **Upload document** in the top bar, or upload from the approval / project context.",
        f"Browse everything under {_link('documents')} — PDF/PNG/JPEG preview when the file is genuine; "
        "other types show download only.",
        "Max size **50 MB**. Empty files and mismatched extensions (e.g. renamed .pdf) are rejected.",
    ]
    if _is_executive(user):
        steps.append(
            "As a Legal Executive you may upload to approvals **assigned to you**, or at project level "
            "where the rules allow; you cannot **verify** documents."
        )
    else:
        steps.append(
            "As a Legal Manager you may upload and **verify** documents (Verified / Rejected / Revision Needed)."
        )
    return steps


def _deadline_steps(user: Mapping[str, Any]) -> list[str]:
    steps = [
        f"Open {_link('deadlines')} for overdue, upcoming windows, follow-ups, and renewals.",
        "Queues use the live dates on each approval (official deadline, validity, renewal due).",
    ]
    if _is_manager(user):
        steps.append(
            "Use **Record verified date** (drawer or Deadlines) to enter a cited statutory date "
            "(official deadline, validity expiry, or renewal due) — Legal Manager only."
        )
    else:
        steps.append(
            "**Record verified date** is Legal Manager only. You can still view dates and work "
            "renewals / expedites on approvals assigned to you."
        )
    return steps


def _expedite_steps(user: Mapping[str, Any]) -> list[str]:
    if _is_manager(user):
        return [
            f"Pending requests appear in the expedite area on {_link('deadlines')}.",
            "Approve or reject (remarks required to reject). Approving sets base priority to "
            "**Critical** and marks the approval Expedited.",
            "A Manager requesting expedite is approved immediately.",
            "You (or the requester) may cancel a pending request; closing the approval cancels it automatically.",
        ]
    return [
        "On an **assigned** approval, use **Request expedite** (reason 5–1000 characters; optional needed-by date).",
        "Only one pending expedite per approval.",
        "A Legal Manager decides from Deadlines; you may cancel your own pending request.",
        f"Track the queue under {_link('deadlines')}.",
    ]


def _renewal_steps(user: Mapping[str, Any]) -> list[str]:
    steps = [
        f"Open {_link('deadlines')} or the approval drawer → **File renewal** / **Manage renewal**.",
        "Each cycle is a separate renewal record (e.g. REN-…). Stages include Initiated → "
        "Submitted → Under Review → Clarification Required → Approved / Rejected / Cancelled.",
        "**Submitted** needs the authority reference and at least one renewal document "
        "(category *Renewal Documents*).",
        "**Approved** needs a new expiry later than the current one; the approval then gets "
        "updated validity / renewal-due dates. An **Expired** approval can become **Approved** again this way.",
    ]
    if _is_executive(user):
        steps.append("As a Legal Executive you may run renewals only on approvals **assigned to you**.")
    return steps


def _project_steps(user: Mapping[str, Any]) -> list[str]:
    if _is_manager(user):
        return [
            _go_to('projects', detail="you’ll land on the **Project Directory**."),
            "At the top right, click the red **New Project** button.",
            "The **Register New Construction Project** form opens. Fill the required fields "
            "(marked *): project code, name, location, project manager, stage, and start date. "
            "RERA number, area, end date and description are optional.",
            "Click **Register Project** at the bottom to save.",
            "To change an existing one later, open its card and use **Edit Project**. "
            "You can also set a cover photo there.",
            "Tip: the app won’t create a duplicate if the code, name+location, or RERA already exists.",
        ]
    return [
        "Only a **Legal Manager** can create a project — the **New Project** button on the "
        "**Projects** page appears for managers, not for Legal Executives.",
        _go_to(
            'projects',
            detail="browse what’s already registered, then click a card for approvals, documents, and timeline.",
        ),
        "Need a new project added? Ask a Legal Manager to use **New Project** → fill the form → "
        "**Register Project**.",
    ]


def _notification_steps(user: Mapping[str, Any]) -> list[str]:
    steps = [
        "Click the **bell** for a quick inbox, or open "
        f"{_link('notifications')} for filters and paging.",
        "Reminders fire around official deadlines, renewal due dates, and validity expiry "
        "(and on successful **Submitted** transitions by email when SMTP is configured).",
        "Use Mark as read / Mark all read; preferences can hide whole kinds (urgent overdue/expired still show).",
    ]
    if _is_manager(user):
        steps.append("**Run check now** on the bell is Legal Manager only (also runs with the daily scheduler).")
    return steps


def _users_steps(user: Mapping[str, Any]) -> list[str]:
    if _is_manager(user):
        return [
            f"Open {_link('users-settings')} to add people, edit role/details, assign Hyderabad/"
            "Bangalore locations for executives, deactivate/reactivate, reset password, unlock.",
            "One-time passwords are shown once; the person must change password at first sign-in.",
            "You cannot change your own role, deactivate yourself, or reset your own password here "
            "(use **Change password** in the user menu).",
            "The **Roles & Permissions** tab is generated from the live server rules.",
        ]
    return [
        "**Users & Settings** is Legal Manager only.",
        "Use the user menu → **Change password** for your own password.",
    ]


# ---------------------------------------------------------------------------
# Intent detection & answering
# ---------------------------------------------------------------------------

_HELP_ASK_RE = re.compile(
    r'\b('
    r'how\s+(do|can|to|does)|'
    r'where\s+(do|can|is|are|to)|'
    r'what\s+(is|are|does)\s+(cscd|this\s+app|the\s+(button|screen|page|tab|field)\b)|'
    r'what\s+can\s+(you|i)\b|'
    r'walk\s*me\s+through|guide\s+me|give\s+(me\s+)?a\s+guide|explain\s+how|show\s+me\s+how|'
    r'help\s+me\s+(with|to)|'
    r'can\s+i\s+(assign|reassign|upload|create|add|verify|expedite|renew|submit|change|edit|delete|open)|'
    r'who\s+can\s+(assign|reassign|upload|verify|expedite|manage|create|edit)|'
    r'permissions?|roles?\s*(and|&)?\s*permissions?|'
    r'navigation|sidebar|which\s+screen|which\s+page|'
    r'why\s+(can\'?t|cannot|won\'?t)|'
    r'what\s+is\s+cscd|about\s+cscd'
    r')\b',
    re.I,
)

# Strong live-record cues — help must not steal these.
_LIVE_RECORD_RE = re.compile(
    r'\b('
    r'LGL-\d{4}-\d+|DOC-\d{4}-\d+|'
    r'list\s+(them|approvals|my|the)|'
    r'how\s+many|'
    r'what\s+(are|is)\s+(the\s+)?|'
    r'which\s+(of\s+my\s+)?(approvals?|projects?|renewals?|documents?)|'
    r'pending\s+approvals?|open\s+approvals?|expired\s+approvals?|overdue\s+approvals?|'
    r'approvals?\s+that\s+are\s+overdue|submission\s+delay|'
    r'due\s+soon|need(?:s|ing)?\s+(my\s+)?attention|'
    r'need(?:s|ing)?\s+renewal|renewals?\s+(due|coming|that\s+need)|'
    r'projects?\s+that\s+need|'
    r'who\s+(is|are)\s+(assigned|the\s+legal\s+executives|taking)|'
    r'progress|workload|distribution\s+of\s+work|'
    r'status\s+of|'
    r'summar(?:y|ise|ize)\s+(the\s+)?(document|doc|pdf)|'
    r'summarise\s+my|summarize\s+my'
    r')\b',
    re.I,
)

# Data-list / record phrasing — never flip these into how-to guides.
_DATA_QUERY_RE = re.compile(
    r'\b('
    r'what\s+(are|is)|which|show\s+(me\s+)?(all|my|the)?|list|how\s+many|'
    r'need(?:s|ing)?\s+(renewal|attention|clarification)|'
    r'pending|overdue|expired|due\s+soon|open\s+approvals?|my\s+open|'
    r'progress|status\s+of|assigned\s+to|workload'
    r')\b',
    re.I,
)


def detect_help_intent(question: str) -> bool:
    """True only for explicit how-to / where-to-click asks — not for live data questions."""
    q = (question or '').strip()
    if not q:
        return False
    # Live/data questions win unless there is also explicit how-to language.
    if _LIVE_RECORD_RE.search(q) and not _HELP_ASK_RE.search(q):
        return False
    if _DATA_QUERY_RE.search(q) and not _HELP_ASK_RE.search(q):
        return False
    # Explicit how-to / where / permissions / "guide me".
    if _HELP_ASK_RE.search(q):
        # "how many …" is a count ask, not how-to.
        if re.search(r'\bhow\s+many\b', q, re.I):
            return False
        return True
    # Do not treat bare feature words ("overdue", "expedite", "deadlines") as guides.
    # Users get the how-to corpus only when they ask how/where/guide/help.
    return False


def match_help_topics(question: str, *, limit: int = 2) -> list[HelpTopic]:
    """Rank help topics by keyword hits in the (already normalised) question."""
    low = (question or '').lower()
    scored: list[tuple[int, HelpTopic]] = []
    for topic in _topics():
        score = 0
        for kw in topic['keywords']:
            if kw in low:
                # Longer phrases weigh more.
                score += 2 + min(len(kw), 24) // 6
        # Extra weight for distinctive action verbs tied to this topic.
        if topic['id'] == 'change-status' and re.search(
            r'\b(submit|submission|status|blocked|blocker|sign-?off)\b', low
        ):
            score += 4
        if topic['id'] == 'assign' and re.search(r'\b(assign|reassign|assignee)\b', low):
            score += 4
        if topic['id'] == 'expedite' and re.search(r'\bexpedite\b', low):
            score += 5
        if topic['id'] == 'renewal' and re.search(r'\b(renew|renewal|validity|expir)\b', low):
            score += 4
        if topic['id'] == 'upload-document' and re.search(
            r'\b(upload|document|attach|verify\s+doc)\b', low
        ):
            score += 3
        if topic['id'] == 'projects' and re.search(
            r'\b(create|add|new|register)\b.{0,24}\bproject|\bproject\b.{0,16}\b(create|add|new|register)\b',
            low,
        ):
            score += 6
        if score:
            scored.append((score, topic))
    scored.sort(key=lambda item: (-item[0], item[1]['id']))
    # Prefer a single focused topic for clear how-to asks.
    if limit > 1 and scored and scored[0][0] >= 8:
        return [scored[0][1]]
    return [t for _, t in scored[:limit]]


def format_help_answer(user: Mapping[str, Any], question: str) -> Optional[str]:
    """Role-aware step-by-step help, or None if no topic matched."""
    topics = match_help_topics(question)
    if not topics:
        # Generic orientation only for broad help asks — not action-specific questions.
        low = (question or '').lower()
        specific = re.search(
            r'\b(submit|assign|reassign|upload|expedite|renew|verify|status|deadline|project)\b',
            low,
        )
        if not specific and (
            detect_help_intent(question) or re.search(r'\bhelp\b', question or '', re.I)
        ):
            topics = [t for t in _topics() if t['id'] in ('what-is-cscd', 'navigation', 'assistant')][:2]
        else:
            return None

    chunks: list[str] = []
    for topic in topics:
        steps = topic['steps_for'](user)
        if not steps:
            continue
        opener = topic.get('opener') or f"Here’s a quick guide to **{topic['title']}**:"
        chunks.append(opener)
        n = 0
        for step in steps:
            if step.startswith('- '):
                chunks.append(step)
            else:
                n += 1
                chunks.append(f"{n}. {step}")
        screens = topic.get('screens') or ()
        if screens:
            primary = screens[0]
            if primary in SCREEN:
                chunks.append(f"Shortcut: {_link(primary)}")
        chunks.append('')

    return '\n'.join(chunks).strip()


def help_should_handle(question: str) -> bool:
    """Gate used by answer_question: help only for explicit how-to / guide asks."""
    q = (question or '').strip()
    if not q:
        return False
    # Named codes / document summarise / live lists stay on the records path.
    if re.search(r'\b(LGL-\d{4}-\d+|DOC-\d{4}-\d+)\b', q, re.I):
        return False
    if re.search(r'\bsummar(?:y|ise|ize)\b', q, re.I) and re.search(
        r'\b(document|doc|pdf|file|approvals?|my\s+open)\b', q, re.I
    ):
        return False
    if _LIVE_RECORD_RE.search(q) and not _HELP_ASK_RE.search(q):
        return False
    if _DATA_QUERY_RE.search(q) and not _HELP_ASK_RE.search(q):
        return False
    if not detect_help_intent(q):
        return False
    # Mixed: "how do I submit my pending approvals" — still help (how), not a list.
    # "list pending approvals" / "approvals that are overdue" stay on live data.
    return True
