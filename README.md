# Legal Approval Management System (LAMS)

An enterprise statutory clearance and legal workflow application custom-built for the **Legal Department** of large real estate and construction enterprises in India.

Inspired by **ServiceNow Legal Service Delivery** (for request management, employee assignment, approval workflows, and executive dashboards) and **Meon RERA Compliance Software** (for project-wise records, registration/reference numbers, compliance tracking, and document organization).

---

## Key Modules & Capabilities

### 1. Dashboard / Overview
- **Real-Time KPIs**: Total Projects, Total Approvals, Pending Clearances, Approved NOCs, Rejected / Shortfall, Overdue Clearances, Upcoming Deadlines (30 days), and Renewals Due (90 days).
- **Interactive Visual Distribution**: Breakdowns across all 9 statutory lifecycle stages.
- **Authority Clearance Statistics**: Clearance rates across HMDA, GHMC, TSRERA, Fire Services, AAI, TSPCB, and HMWSSB.
- **Immediate Attention Queue**: Direct alerts for overdue applications, authority clarification notices, and approaching milestones.
- **Recent Approval Activity Feed**: Real-time audit trail of status updates, remarks, reassignments, and uploads.
- **Project Clearance Health Table**: Progress bars and completion percentages for every active development.

### 2. Project Management
- **Central Project Directory**: Searchable and filterable by status, location, manager, and RERA registration number.
- **Complete Project Profiles**:
  - Full project metadata (location, code, manager, dates, built-up area, RERA number).
  - All associated statutory approvals with live statuses, reference numbers, and deadlines.
  - Project-specific document repository with preview and download.
  - Project compliance timeline and audit trail.

### 3. Statutory Approval Management (Core Module)
- **Authorities Supported**:
  - **HMDA** (Hyderabad Metropolitan Development Authority): Master Plan Sanction, Layout & Technical Approvals.
  - **GHMC** (Greater Hyderabad Municipal Corporation): Multi-Storeyed Building (MSB) Sanctions, Plinth Inspection, Occupancy Certificate (OC).
  - **Telangana RERA** (Real Estate Regulatory Authority): Project Registration, Quarterly Progress Reports (QPR).
  - **Fire Services** (State Disaster Response & Fire Services Dept): Provisional Fire NOC & Final Fire NOC.
  - **Airports Authority of India (AAI)**: NOCAS Aeronautical Study & Height Clearance (AMSL/AGL).
  - **Telangana Pollution Control Board (TSPCB)**: Consent for Establishment (CFE), Environmental Clearance (EC), Consent for Operation (CFO).
  - **HMWSSB (Water & Sewerage)**: Drinking Water Feasibility NOC & Permanent Sewerage Connection Sanction.
  - **TSSPDCL (Electricity)**: High Tension (HT) Substation Feasibility and Dedicated Transformer Yard Sanctions.
  - **Revenue Department / District Collectorate**: Title Clearance Verification & NALA Land Conversion Orders.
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
- **High-Fidelity Document Viewer**: Realistic simulated letterheads, official seals, and digital archive verification.
- **Direct File Downloads**: Serves genuine PDF/text files from secure storage.
- **Verification Workflow**: Legal Managers can inspect dossiers and mark them as `Verified` or `Rejected / Revision Needed`.

### 6. Deadlines and Renewals Management
- **Prioritized Queues**:
  1. *Overdue Applications*: Highlighted in bold red with days overdue.
  2. *Upcoming Deadlines*: 7-day, 15-day, and 30-day statutory windows.
  3. *Awaiting Follow-up*: Applications filed &gt; 25 days ago without progress.
  4. *Certificates Approaching Expiry & Renewals*: Proactive alerts for 3-year / 5-year NOC validity expirations.
- **Section 6 Compliance**: Allows authorized employees to record verified statutory deadlines with official Act/Rule citations (e.g., *TS-bPASS Act 2020 Sec 7*, *Telangana Fire Services Act 1999 Sec 13(2)*).

### 7. Reports & CSV Export
- 6 Ready-to-use analytical reports with live tabular views:
  1. Project-Wise Approval Status
  2. Authority-Wise Compliance Speed
  3. Pending and Overdue Statutory Approvals
  4. Employee-Wise Workload & Assignment
  5. Upcoming Expiries & Renewals Schedule
  6. Approval Completion History & Fees
- **One-Click CSV Export**: Downloads RFC-4180 compliant CSV files with full metadata.

### 8. Role-Based Access Control (RBAC) & Personas
- **Admin** (*Vikramaditya Sharma - Chief Legal Officer*): Full system access, project registration, audit review.
- **Legal Manager** (*Pooja Nambiar - Manager Regulatory Affairs*): Assign approvals, review stages, verify documents, and manage deadlines.
- **Legal Executive** (*Kiran Kumar Reddy / Sneha Ananth*): Update assigned approvals, file submissions, upload documents, and cure clarification notices.
- **Management** (*Sanjay Singhania - Managing Director*): Read-only executive dashboard, board reports, and risk monitoring.
- **Instant Persona Switcher**: Top navbar lets users easily switch personas to test any role.

---

## Technical Stack & Architecture

- **Backend**: Python with Flask 3.1.3 REST API (clean routes, error handling, file streaming).
- **Database**: SQLite3 (`legal_approvals.db`) with relational foreign keys, check constraints, and indexed queries.
- **Frontend**: React 18 SPA with Tailwind CSS, custom ServiceNow-inspired enterprise theme (`#0b192c`, `#0f2744`, `#1b365d`), SVG icon engine, interactive visual charts, modals, drawers, and live data synchronization.
- **Storage**: Dedicated `uploads/` directory structured for future S3/Azure Blob enterprise storage migration.

---

## Quick Start Instructions

### Running the Application

1. Open PowerShell or Command Prompt in this folder (`c:\Users\Chow\Desktop\MyHome`).
2. Run the server:
   ```cmd
   python app.py
   ```
   *Or double-click `run_app.bat`.*
3. Open your browser and navigate to:
   **http://127.0.0.1:5000**

### Running Automated Verification Tests

```cmd
python verify_system.py
```
*Executes all 8 unit & integration test suites validating all prompt requirements.*
