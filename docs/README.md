# Legal Approval Management System (LAMS)

An enterprise statutory clearance and legal workflow application custom-built for the **Legal Department of My Home Group**, a real estate and construction enterprise in India. The screens use a My Home Group red-and-white theme.

> **The sample records are demo data.** The projects carry real My Home Group project names (My Home Avatar, Bhooja, Tridasa, Krishe, Ankura and Mangala), but everything else (stages, dates, sizes, RERA and authority reference numbers, approvals, documents, people, notifications) is invented for demonstration and testing. See section 14.

Inspired by **ServiceNow Legal Service Delivery** (for request management, employee assignment, approval workflows, and executive dashboards) and **Meon RERA Compliance Software** (for project-wise records, registration/reference numbers, compliance tracking, and document organization).

---

## Key Modules & Capabilities

### 1. Dashboard / Overview
- **Real-Time KPIs**: Total Projects, Total Approvals, Pending Clearances, Approved NOCs, Rejected / Shortfall, Overdue Clearances, Upcoming Deadlines (30 days), and Renewals Due (90 days).
- **Interactive Visual Distribution**: Breakdowns across all 9 statutory lifecycle stages.
- **Authority Clearance Statistics**: Clearance rates across the seven canonical authorities (AAI, Irrigation & CAD, SEIAA, Fire Services, HMDA, Telangana RERA, TSPCB).
- **Immediate Attention Queue**: Direct alerts for overdue applications, authority clarification notices, and approaching milestones. Legal Executives see only items for approvals assigned to them in their locations.
- **Recent Approval Activity Feed**: Real-time audit trail of status updates, remarks, reassignments, and uploads (scoped the same way for Legal Executives).

### 2. Project Management
- **Central Project Directory**: Searchable and filterable by status, location, manager, and RERA registration number.
- **Complete Project Profiles**:
  - Full project metadata (location, code, manager, dates, built-up area, RERA number).
  - All associated statutory approvals with live statuses, reference numbers, and deadlines.
  - Project-specific document repository with preview and download.
  - Project compliance timeline and audit trail.

### 3. Statutory Approval Management (Core Module)
- **Authorities Supported** (seven only — see `server/catalog.py`):
  - **AAI** — NOC for Height Clearance (NOCAS).
  - **Irrigation & CAD** — Irrigation Approval.
  - **SEIAA** — environmental clearance.
  - **Fire Services** — Fire NOC.
  - **HMDA Planning** — Building Permit / layout & technical sanctions.
  - **Telangana RERA** — RERA Registration.
  - **TSPCB** — Consent for Establishment (Expansion).
- **All 9 Statutory Statuses**:
  `Draft`, `Documents Pending`, `Ready for Submission`, `Submitted`, `Under Review`, `Clarification Required`, `Approved`, `Rejected`, `Expired`.
- **Complete Audit Trail**: Maintains timestamped log of who changed what, old status -> new status, and progress remarks.

### 4. Approval Assignment & Workflow (ServiceNow Style)
- **8-Stage Lifecycle**: Initiation -> Assignment -> Document Collation -> Government Filing -> Department Review -> Clarification Cure -> Final NOC -> Monitoring & Renewal.
- **Interactive Visual Chevron Pipeline Tracker**: Shows current stage, preceding completed stages, and next milestones.
- **Internal Legal Review & Sign-Off**: Workflow allows Legal Managers to request technical reviews, record caveats, and certify compliance before submission.
- **Reassignment & SLA Management**: Reassign cases with specific directives and track assigned executive workloads.

### 5. Centralized Document Repository (Meon RERA Inspired)
- **Document Categorization**: Application Forms, Building Plans, NOCs, Registration Certificates, Approval Letters, Supporting Documents, Renewal Documents.
- **Real Previews**: A genuine PDF opens in an embedded viewer and a genuine PNG/JPEG shows as an image. The file's signature must match its extension, so a renamed or mock file is never shown as a PDF or image. DOCX, XLSX, DWG and every other type show "Preview is not available for this file type" with a Download button. Binary content is never decoded as text.
- **Safe Delivery**: Only verified PDF/PNG/JPEG are served inline (with `nosniff` and a locked-down Content-Security-Policy). Everything else is attachment-only, so uploaded HTML, SVG or script can never run in the app origin.
- **Faithful Downloads**: The original filename and extension are kept (including upper case such as `.PDF`) and the MIME type comes from the extension. A record whose file is missing returns a clear 404 and shows "File unavailable"; nothing is ever created to replace it.
- **Upload Validation**: A file is required (no file means a validation error and no record), names are sanitised, empty files are rejected, files named `.pdf`, `.png`, `.jpg` or `.jpeg` must really be one, and the limit is 50 MB. Any other file type is still accepted and stored as-is. Existing files are never overwritten, and server paths are never shown.
- **Who can do what**: everyone signed in can list, preview and download; Legal Manager and Legal Executive can upload (an Executive only to approvals assigned to them, or at project level); only a Legal Manager can verify; deleting is Legal Manager, or an Executive for their own uploads or documents on their approvals.
- **Verification Workflow**: Legal Managers can inspect dossiers and mark them as `Verified` or `Rejected / Revision Needed`.

### 6. Deadlines and Renewals Management
- **Prioritized Queues**:
  1. *Overdue Applications*: Highlighted in bold red with days overdue.
  2. *Upcoming Deadlines*: 7-day, 15-day, and 30-day statutory windows.
  3. *Awaiting Follow-up*: Applications filed &gt; 25 days ago without progress.
  4. *Certificates Approaching Expiry & Renewals*: Proactive alerts for 3-year / 5-year NOC validity expirations.
- **Section 6 Compliance**: Legal Managers can record verified statutory deadlines with official Act/Rule citations (e.g., *TS-bPASS Act 2020 Sec 7*, *Telangana Fire Services Act 1999 Sec 13(2)*).

### 7. Reports & CSV Export
Both **Legal Manager** and **Legal Executive** may view reports and download CSV. Ready-to-use analytical reports with live tabular views include:
  1. Project-Wise Approval Status
  2. Authority-Wise Compliance Speed
  3. Pending and Overdue Statutory Approvals
  4. Employee-Wise Workload & Assignment
  5. Upcoming Expiries & Renewals Schedule
  6. Approval Completion History & Fees
- **One-Click CSV Export**: Downloads RFC-4180 compliant CSV files with full metadata.

### 8. Login, Sessions & Role-Based Access Control (RBAC)
Users sign in with a **username and password** (no company email, SSO or external provider yet - this is the local testing phase). Passwords are stored only as Werkzeug scrypt hashes. Sessions are server-side: the browser holds an opaque HttpOnly cookie, sessions expire after 30 minutes idle / 12 hours absolute, logout and account deactivation take effect immediately, 5 failed logins lock the account for 15 minutes, and all state-changing requests require a CSRF token.

Only two roles exist: **Legal Manager** and **Legal Executive**. Former Admin accounts are migrated to Legal Manager; former Management accounts to Legal Executive. Permissions are enforced on the **Flask backend** (`auth.ACCESS_RULES`, default-deny); the frontend only hides controls as a convenience. The live *Roles & Permissions* matrix in *Users & Settings* is generated from the same rules.

| Role | Can do |
|------|--------|
| **Legal Manager** | Administer the system: register and edit projects, assign / reassign approvals, internal review sign-off, verify documents, record verified regulatory dates, manage users and location assignments, run the reminder check, view and export the full audit history (including sign-in and user events), city location toggle, and all case work. Sees organisation-wide dashboard figures. Unrestricted for project locations / alerts. |
| **Legal Executive** | Handle assigned work: create approvals (for themselves), update status / priority, upload or delete documents, request expedite, and run renewals **only on approvals assigned to them**. View projects, approvals, deadlines, notifications and reports. Dashboard Immediate Attention, Recent Activity and *My work* are scoped to their assignments and locations. Cannot register projects, reassign cases, sign off internal review, verify documents, manage users, or read the audit history. |

Identity for the activity log, uploads and verification always comes from the signed-in session, never from the request body.

To replace local login with the company system later, swap `auth.authenticate_local()`.

### 9. Registering a Project
Only a **Legal Manager** can register or edit projects. Legal Executives see the *New Project Profile* / *Edit Project* controls disabled with the reason beside them, and the backend returns 403 regardless.

Required: project code (2-40 characters: letters, digits, `. _ / -` and spaces), name, location, project manager, stage and start date. Optional: type, RERA number, area, expected end date (not before the start date) and description. Errors are shown next to each field. Duplicates are rejected with a 409 and a message naming the existing project: the same code, the same name at the same location, or the same RERA number (all case-insensitive). A project is only created if everything succeeds; existing projects are never overwritten.

### 10. Automatic In-App Notifications
A daily check creates reminders from the real dates in the database. It runs on its own, whether or not anyone opens the dashboard, as long as the app is running (or the command-line check is scheduled, see below).

| Reminder | Date used | Applies to |
|----------|-----------|------------|
| Due date | `official_deadline` | Approvals not Approved, Rejected or Expired |
| Renewal | `renewal_due_date` | Approvals with Renewal Required, or Expired; not Rejected |
| Validity expiry | `validity_expiry_date` | Same as renewal |

Each is sent exactly **30 days, 7 days and 1 day before**, and once when the date has **passed** (overdue or expired). Missed days are not back-filled. If a date is changed, reminders for the new date are sent. Due dates and renewal dates are independent streams. Missing or invalid dates are skipped.

**Recipients**: the assigned employee(s); the supervisors of the approval (the manager who assigned it, or the internal reviewer; if none is linked, all active Legal Managers). Legal Managers also receive one **daily summary** when something is overdue, due within 7 days or renewing within 30 days. Inactive users get nothing. A reminder is never sent twice to the same person for the same approval, type, milestone and date. Location filtering applies to executives; Legal Managers are unrestricted across locations. People assigned to an approval always receive alerts for that case even outside their home location.

Everyone sees only their own notifications. Click the bell to see them, open one to jump to its approval or project (this also marks it read), or use *Mark as read* / *Mark All Read*.

**Running the check**
- Automatic: on startup and daily at 07:00 while `run_app.bat` / `python server/app.py` runs. `CSCD_NOTIFY_TIME=HH:MM` changes the time; `CSCD_DISABLE_SCHEDULER=yes` turns it off.
- From the app: *Run check now* in the bell (Legal Manager only).
- From the command line: `run_notification_check.bat` (or `python server/run_notifications.py` with `PYTHONPATH=server`). `--dry-run` writes nothing. Use this with Windows Task Scheduler if the app is not always running.
- `CSCD_TODAY=YYYY-MM-DD` pretends it is another date (testing only).

Notifications live in the existing `notifications` table (new columns for recipient, reminder type, milestone, target date and a de-duplication key) plus a small `notification_runs` log. The migration is additive and runs automatically.

### 9a. Self-registration, Gmail verification and onboarding
New people can create their own account from the welcome screen:

1. **Welcome** → Sign in, or **Create an account with Gmail**
2. **Register** with full name, `@gmail.com` address, username, password, optional phone, and a **role**: Legal Executive or Legal Manager (Admin and Management are refused).
3. **Verify Gmail** — a 6-digit code is emailed via the SMTP settings in `.env`. Enter it to unlock sign-in.
4. **Sign in** with username or Gmail + password.
5. **Onboarding** (four short pages: welcome, profile, where to work, ready) before the main application opens.

API: `POST /api/auth/register`, `/api/auth/verify-email`, `/api/auth/resend-verification`, `/api/auth/complete-onboarding`. Codes expire in 30 minutes. With `CSCD_DISABLE_EMAIL=yes` the code is returned as `debug_verification_code` for local testing (never enable that in production).

### 10a. Email reminders (SMTP)
The same daily check also sends **email** over Gmail SMTP (`mail.py`), using credentials from a project `.env` file:

```
EMAIL=your.address@gmail.com
PASSWORD=your-google-app-password
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
```

Copy `.env.example` to `.env` and fill it in. `.env` is gitignored and must never be committed. Install `python-dotenv` (`pip install -r requirements.txt`). For Gmail you need an [App Password](https://myaccount.google.com/apppasswords) (not your normal login password).

| Who | When |
|-----|------|
| Assigned **Legal Executives** | Official deadline (open approvals), validity expiry or renewal due is **30 / 15 / 10 / 7 / 3 / 2 / 1** days away, **due today (0)**, or has passed (overdue) |
| **Legal Managers** (location-filtered for mail) | That date is **7 / 3 / 2 / 1** days away, **due today (0)**, or has passed (overdue — critical window) |
| Assigned **Legal Executives** and **Legal Managers** (same location rules as reminders) | Immediately when an approval **successfully transitions to Submitted** — after the status is saved, not via the deadline scheduler. The message includes project, approval, authority and submission date |

Emails go to each user's `email` column in the `users` table. Sample / demo addresses (`@myhomegroup.example`) will not deliver until you replace them with real addresses. Each (person, approval, type, milestone, date) is stored in `email_dispatches` so a successful send is never repeated; failed attempts are retried on the next run. Submitted notices use reminder type `SUBMISSION` / milestone `ON_SUBMIT` and the submission date as the de-dupe key. Set `CSCD_DISABLE_EMAIL=yes` to turn sending off (the automated tests do this and mock SMTP so no real mail is sent). SMTP failures are logged and never roll back the in-app reminders or the Submitted status. Each alert includes an **Open CSCD** button that deep-links to that approval (`CSCD_PUBLIC_URL/#/approval/<id>`; default `http://127.0.0.1:5000`). After sign-in the approval detail opens so renewal or deadline work can start immediately.

### 11. Approval Workflow, Priority Escalation, Expedite, Renewals and Regulatory Dates
All rules below are enforced by the server (`workflow.py`, `lifecycle.py`); the screen only mirrors them. The nine statuses are unchanged.

**Allowed status moves** (anything else returns 409):

| From | To |
|------|----|
| Draft | Documents Pending, Ready for Submission |
| Documents Pending | Draft, Ready for Submission |
| Ready for Submission | Draft, Documents Pending, Submitted |
| Submitted | Under Review, Clarification Required, Approved, Rejected |
| Under Review | Clarification Required, Approved, Rejected |
| Clarification Required | Under Review, Submitted, Approved, Rejected |
| Approved | Expired (automatic when the validity date passes) |
| Rejected | Draft (Legal Manager only, remarks required) |
| Expired | none directly; leaves only through an approved renewal |

**Gates**: *Ready for Submission* needs at least one document. *Submitted* needs the internal review to be *Review Approved* (Legal Manager sign-off). *Approved* needs a reference number, and a validity date that is not in the past when renewal is required. Remarks are required for *Clarification Required*, *Rejected* and re-opening. Missing input returns 400, state conflicts 409. `GET /api/approvals/<id>/workflow` lists the moves and blockers for the signed-in user.

**Priority escalation**: each approval has a human `base_priority` and an effective `priority` = the higher of the base and a date floor. Floor: **Critical** when the governing date has passed or is within 7 days, **High** within 15 days, **Medium** within 30 days. The governing date is the official deadline for open approvals; for Approved approvals that need renewal it is the earlier of the renewal due date (unless a renewal is already filed) and the validity expiry. Rejected, Expired and untracked Approved are not escalated. Automatic changes are logged as System / Automated (`PRIORITY_ESCALATED`, `PRIORITY_REDUCED`), the reason is shown beside the badge, and escalation sends one de-duplicated notification. A manual priority lower than the date floor is stored as the base but the effective priority stays at the floor; lowering an expedited approval below Critical is refused (409).

**Expedite requests**: a Legal Executive requests expedite on an assigned approval (reason of 5-1000 characters, optional needed-by date); one pending request per approval. A Legal Manager requesting it is approved immediately. Approval sets the base priority to Critical and marks the approval *Expedited*. Legal Managers approve or reject (remarks required for reject) from the *Expedite requests* queue in Deadlines; the requester or a Legal Manager can cancel. Pending requests are cancelled automatically when the approval closes.

**Renewals**: a separate `renewals` record per cycle (`REN-2026-001`, ...), one active renewal per approval. Stages: Initiated, Submitted, Under Review, Clarification Required, Approved, Rejected, Cancelled. *Submitted* needs the authority reference number and at least one renewal document. *Approved* needs a new expiry date later than the current expiry and the decision date. On approval the approval receives the new validity and renewal due dates (default 90 days before expiry), an Expired approval becomes Approved again, the replaced dates stay on the renewal record, and a verified-date entry is written. Renewal documents are uploaded from the renewal screen (category *Renewal Documents*). Renewal due reminders stop once a renewal has been filed. Legal Executives may start and advance renewals only on approvals assigned to them.

**Regulatory date tracking**: *Record Verified Regulatory Date* is **Legal Manager only**. It accepts the date type (official deadline, validity expiry or renewal due date), the Act / Rule citation, and an optional source document. The previous date and who entered it are kept. A date shows **Verified** only while it equals the latest cited entry, so a later edit removes the tag. Official deadlines cannot be set on closed approvals, and validity / renewal dates cannot be set on rejected ones. Changes to tracked dates are logged as `DATES_CHANGED`.

**Internal review**: Legal Managers can set Pending Review, Review Approved or Changes Requested (comments required for the last). History is kept. Changes Requested on a Ready for Submission approval moves it back to Documents Pending.

**Automatic upkeep** (`workflow.run_maintenance`): expires Approved approvals whose validity date has passed (logged as System) and refreshes priorities. It is idempotent and runs with the daily scheduler, *Run check now*, `run_notifications.py`, and when an approval is changed. It never runs while data is only being read.

| Action | Legal Manager | Legal Executive |
|--------|:-------------:|:---------------:|
| Change status within the rules | yes | assigned only |
| Reopen a rejected approval | yes | no |
| Set priority manually | yes | assigned only |
| Request expedite | yes (instant) | assigned only |
| Approve / reject expedite | yes | no (may cancel own request) |
| Start and run renewals | yes | assigned only |
| Record verified regulatory dates | yes | no |
| View and export reports | yes | yes |
| View and export audit history | yes | no |

There is no separation of duties: the person who signs off an internal review may also submit the approval.

### 12. Notifications Inbox, Users & Roles, Audit History, Dashboard and Reports

**Notifications inbox.** The bell has All / Unread tabs, *Mark as unread* and *Remove*, and links to a full *Notifications* page with filters (read state, kind, level, search), paging, *Mark all read*, *Clear read* and *Preferences*. Read, unread, removed and preference state are per person; nothing one person does changes another person's inbox. Preferences switch off whole kinds (due dates, renewals, workflow, daily summary, account). A switched-off kind is hidden from the bell and the unread count, never deleted. Urgent alerts (overdue and expired) are always shown.

**User and role management (Legal Manager only).** *Users & Settings* lets a Legal Manager add a person (with or without a sign-in), edit details and role, assign Hyderabad / Bangalore locations for executives, deactivate and reactivate, reset a password, create a sign-in later, and unlock a locked account. A sign-in is created with a one-time password that is shown once; the person must choose their own password at first sign-in (and after any manager reset). Passwords are never stored in readable form, never written to the audit history and never returned by the API. The *Roles & Permissions* tab is generated from the live access rules, so it cannot drift from what the server enforces. Only Legal Manager and Legal Executive may be assigned; Admin and Management are refused.

| Safeguard | Behaviour |
|-----------|-----------|
| Own account | A Legal Manager cannot change their own role, deactivate themselves or reset their own password here (use *Change password*) |
| Last Legal Manager | The last active Legal Manager cannot be demoted or deactivated (`last_manager`) |
| Open approvals | Deactivating someone with open approvals requires choosing a new assignee or leaving them unassigned |
| Sessions | Role change, deactivation and reset sign the person out everywhere |
| Assignment | Approvals can only be assigned to an active Legal Manager or Legal Executive |
| Deactivation | History is kept; there is no hard delete of users |

**Audit history.** An append-only `audit_events` table (database triggers reject updates and deletes) records approval, document, project, report/export, system, sign-in and user-management events: who, what, when, previous and new value, the approval and project (kept even if later deleted) and the source IP. Existing activity history is copied in once on first start. Legal Managers see the complete history, including AUTH and USER events. Legal Executives have no access. Filter by category, action, person, date range and text; page through results; export the filtered view to CSV (formula-safe, and the export is itself audited). Failed sign-ins for unknown usernames are not recorded.

**Dashboard.** The Overview adds priority distribution, deadline buckets, approvals waiting at an authority, workload per person, a six-month trend and a *My work* panel. Legal Executives see assigned-and-location-scoped figures and a personal registration trend; Legal Managers see organisation-wide figures.

**Reports.** Filters for project, authority, assignee, status and priority apply to every report and CSV. Reports include Priority & Escalation, Expedite Requests and Renewal Cycles, with matching CSV downloads. Both Legal Manager and Legal Executive may view and export reports.

### 13. Refinements: expedite closure, Edit Project, stage meanings, labels and renewal counts

- **Expedite ends when the approval closes.** When an approval becomes Approved, Rejected or Expired it stops being Expedited and loses the Critical priority the expedite gave it; the priority returns to what it was before (never Critical). The expedite request, who decided it and when, and the date it was expedited are kept; the request gains an *ended* date and reason (shown under Expedite Requests, in the Expedite Requests report and its CSV) and an `EXPEDITE_ENDED` entry is logged. A pending request is cancelled as before. A Rejected approval reopened by a manager can be expedited again. Closed approvals that still carried an old flag are cleaned up by the daily maintenance.
- **Edit Project.** Legal Managers see *Edit Project* on every project card and on the project profile. The form is prefilled; the project code is fixed. Only the fields sent are changed and validated like registration (stage must be one of the five, dates in order, no duplicate name and location or RERA number). Every change is written to the activity log in the same transaction: stage changes as `PROJECT_STAGE_CHANGED` (previous and new stage) and other fields as `RECORD_UPDATED`; both appear in the audit history. Saving without changes does nothing. Legal Executives cannot edit projects.
- **Project stages.** Planning, Statutory Clearance, Under Construction, Finishing Stage and Handover. Each is explained in a *What do the stages mean?* guide on the Projects page, as a tooltip on every stage badge, on the project profile and beneath the stage field when editing.
- **One Refresh button.** The same *Refresh* button (with a *Refreshing...* state) is used on Overview, All Approvals, My Assigned, Document Repository and Deadlines & Renewals.
- **One renewal rule.** The dashboard *Renewals Due* figure and the Deadlines *Renewals (90d)* card use the same rule: Approved approvals that track renewal whose renewal-due or validity-expiry date (the earlier one) is within 90 days or already past, plus every Expired approval. Each row says which date it counts to. The *Follow-up (25+d)* card lists Submitted, Under Review and Clarification Required approvals submitted 25 or more days ago; the wording is taken from the same thresholds the server uses. The Reports renewal schedule remains the full list.
- **One upload button.** The approval drawer has a single *Upload* control (in Attached Documents).
- **One set of status labels.** The nine statuses (Draft, Documents Pending, Ready for Submission, Submitted, Under Review, Clarification Required, Approved, Rejected, Expired) are named the same on every screen; *Open* and *Closed* mean the groups of six and three.

### 14. My Home Group branding and demo data

- **Theme.** A red-and-white theme (primary red `#e61a23`, black `#211f20`, from the official logo): red sidebar with a white active item, red buttons and links, white content area. The `brand` colour scale is defined in `templates/index.html` (Tailwind config) and `static/css/style.css`. Status colours keep their meaning (amber, green, blue, rose and so on), so a red badge still means rejected or overdue.
- **Logo.** The official My Home Group logo is `static/img/my-home-group-logo.png` (transparent background; also the browser tab icon). The `BrandLogo` component in `static/js/app.js` shows it on a white tile over the red sidebar and sign-in page, and falls back to plain text if the file cannot load. To change it, replace that PNG.
- **Names.** All "Pride Infrastructure" branding is replaced with My Home Group (page title, login, sidebar, company profile, sample documents, e-mail addresses `@myhomegroup.example`, batch file titles). The five sample projects are My Home Avatar, Bhooja, Tridasa, Krishe and Ankura, and a sixth, My Home Mangala, has no approvals yet.
- **Demo data is labelled.** A *Demo data* badge is shown in the top bar and a note on the sign-in page (`DEMO_MODE` in `static/js/app.js`; set it to `false` only when the database holds real records). Project descriptions start with "DEMO DATA", RERA and authority reference numbers start with `DEMO-`, the sample verified-deadline references start with "DEMO - ", and every generated sample document begins "DEMO DOCUMENT - NOT AN OFFICIAL RECORD". Locations are only "Hyderabad, Telangana", and project types, sizes, stages and dates are placeholders: use *Edit Project* to enter real details.
- **Existing databases are not changed.** Only a fresh seed uses the new names. The original `legal_approvals.db` and its `uploads` folder are never modified. To load the new names into the development database, re-seed it as described under *Running the Application* (`CSCD_ALLOW_SEED=yes`, then `python server/seed.py` with `PYTHONPATH=server`); this replaces the development sample data, and login accounts are kept.

---

## Technical Stack & Architecture

- **Backend**: Python with Flask 3.1.3 REST API (clean routes, error handling, file streaming).
- **Database**: SQLite3 (`legal_approvals.db`) with relational foreign keys, check constraints, and indexed queries.
- **Frontend**: React 18 SPA with Tailwind CSS, custom ServiceNow-inspired enterprise theme (`#0b192c`, `#0f2744`, `#1b365d`), SVG icon engine, interactive visual charts, modals, drawers, and live data synchronization.
- **Storage**: Dedicated `uploads/` directory structured for future S3/Azure Blob enterprise storage migration.

---

## Quick Start Instructions

### Running the Application

1. Open PowerShell or Command Prompt in this folder.
2. The application has **no default database or uploads location** and refuses to start unless both are set explicitly. For development, either double-click `run_app.bat` (it sets the variables below) or set them yourself:

   Prefer `run_app.bat` (sets `PYTHONPATH=server` and the paths below). Or:

   PowerShell:
   ```powershell
   $env:CSCD_DATABASE_PATH = "$env:LOCALAPPDATA\CSCD\dev-data\legal_approvals.db"
   $env:CSCD_UPLOAD_FOLDER = "$env:LOCALAPPDATA\CSCD\dev-data\uploads"
   $env:PYTHONPATH = "$PWD\server"
   python server\app.py
   ```
   Command Prompt:
   ```cmd
   set CSCD_DATABASE_PATH=%LOCALAPPDATA%\CSCD\dev-data\legal_approvals.db
   set CSCD_UPLOAD_FOLDER=%LOCALAPPDATA%\CSCD\dev-data\uploads
   set PYTHONPATH=%CD%\server
   python server\app.py
   ```
   To load sample data into the development database first, also set `CSCD_ALLOW_SEED=yes` and run `python server\seed.py` with `PYTHONPATH=server` (seeding refuses the original `legal_approvals.db` and anything inside OneDrive).
3. Open your browser and navigate to **http://127.0.0.1:5000** and sign in.

### Production (Linux / Gunicorn)

For a Linux host (including shared GPU servers), use **Gunicorn** with persistent paths under `/var/lib/cscd`, a private `.env`, nginx for TLS, and optional systemd units. Full steps: **[DEPLOYMENT.md](DEPLOYMENT.md)**. Do not point production at the project-root `legal_approvals.db`. This repository prepares the config only — deploy when you choose to follow that guide on the server.

### Test Accounts (development only)

Run `setup_dev_accounts.bat` once. It adds login credentials to the development database only (it refuses the original `legal_approvals.db` and anything in OneDrive), and writes the generated passwords to `%LOCALAPPDATA%\CSCD\dev-data\DEV_CREDENTIALS.txt`:

| Username | Role |
|----------|------|
| `legal_exec` | Legal Executive |
| `legal_manager` | Legal Manager |
| `admin` | Legal Manager (username kept for local credentials; not a separate Admin role) |

Re-running keeps existing passwords; use `setup_dev_accounts.bat --reset-passwords` to generate new ones. The app refuses to start against the original or any OneDrive database, because login needs additive schema changes.

### Running Automated Verification Tests

All tests build their own isolated temporary database. Prefer `run_tests.bat`, or:

```cmd
set PYTHONPATH=%CD%\server;%CD%\tests
python tests\verify_system.py
python tests\verify_regressions.py
python tests\verify_auth.py
python tests\verify_projects_notifications.py
python tests\verify_documents.py
python tests\verify_workflow.py
python tests\verify_improvements.py
python tests\verify_refinements.py
python tests\verify_branding.py
python tests\verify_mail.py
python tests\verify_registration.py
python tests\verify_deploy.py
```
*`verify_auth.py` covers login, sessions, CSRF, lockout, the full role-by-endpoint matrix, and database safety. `verify_projects_notifications.py` covers project registration and the notification system with pinned test dates. `verify_documents.py` covers preview, download, missing files, upload validation and document access using genuine PDF/PNG/JPEG fixtures.*
*`verify_improvements.py` covers the notification inbox and preferences, user and role management with its safeguards, audit history (immutability, access, filters, export), dashboard additions and report filters.*
*`verify_refinements.py` covers expedite ending on closure, Edit Project (permissions, validation, logging), the shared renewal and follow-up rules, the stage explanations, and static checks of the screen labels and buttons.*
*`verify_branding.py` covers the My Home Group names and red theme, the text logo, and that every sample project, approval reference, document and e-mail address is labelled as demo data (including that old sample files are refreshed while other files are never touched).*
*`verify_mail.py` covers SMTP validity / renewal / official-deadline emails (executives at 30/15/10/7/3/2/1 + due today + overdue; managers at 7/3/2/1 + due today + overdue), immediate Submitted notices (after status commit, same recipient rules, de-dupe), dry-run safety, the `.env` setup — with SMTP mocked and `CSCD_DISABLE_EMAIL=yes` so nothing is really sent.*
*`verify_registration.py` covers Gmail self-registration, email verification, sign-in with Gmail, onboarding, and that unverified accounts cannot sign in.*
*`verify_deploy.py` covers Gunicorn / WSGI artifacts, `.env.example` production keys, and that production paths never target the original project-root database.*
