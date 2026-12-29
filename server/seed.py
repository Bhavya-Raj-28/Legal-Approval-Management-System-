"""
Database seed script: DEMO data (sample projects, approvals, documents and people) for My Home Group.
Every record is invented for demonstration and testing; none of it is an official record.
Fills projects, authorities, users, statutory approvals, documents, activity logs, and notifications.
"""
import os
import sqlite3
from datetime import datetime, timedelta
from database import (
    assert_seed_allowed, development_data_dir, init_db, protected_database_reason, reset_audit_for_reseed,
)
from catalog import AUTHORITY_SEED

DEMO_BANNER = (
    "*** DEMO DOCUMENT - SAMPLE DATA FOR TESTING ONLY - NOT AN OFFICIAL RECORD OF ANY AUTHORITY ***\n"
    "Names, numbers and dates below are invented for the My Home Group demonstration data.\n\n"
)
# Older versions of this seed wrote sample files with other branding; those files are regenerated.
_OLD_SAMPLE_MARKERS = ('Pride Infrastructure', 'PRIDE INFRASTRUCTURE', 'Pride Skyview', 'Emerald Meadows', 'Horizon Cyber Park')


def create_sample_document_files(uploads_dir):
    """Generates sample document files in uploads/. Every file says it is demo data."""
    sample_files = {
        'hmda_layout_sanction_PRJ001.pdf': """HYDERABAD METROPOLITAN DEVELOPMENT AUTHORITY (HMDA)
PLANNING & URBAN DEVELOPMENT DIVISION, HYDERABAD, TELANGANA
File No: DEMO-HMDA/DEV/PLG/0892 | Technical Sanction Order No: DEMO-4421
Project: My Home Avatar (demo record)
Applicant: My Home Group

SANCTION ORDER & MASTER PLAN CLEARANCE (SAMPLE)
1. The technical sanction is hereby accorded for multi-storeyed residential development comprising 4 Towers (Stilt + 4 Cellars + Ground + 35 Floors) on the demo site.
2. Subject to strict adherence to Hyderabad Metropolitan Development Authority Building Rules, 2012, and NBC 2016 Part-IV.
3. Floor Space Index (FSI) sanctioned: sample value 4.25 under TS-bPASS guidelines.

Authorized Signatory (sample),
Metropolitan Commissioner, HMDA
Date of Sanction: 15-Jan-2025 | Digital Signature: none (demo)
""",
        'fire_noc_provisional_PRJ001.pdf': """TELANGANA STATE DISASTER RESPONSE AND FIRE SERVICES DEPARTMENT
Office of the Director General, State Fire Service Headquarters, Hyderabad
NOC File Reference: DEMO-TS-FIRE-NOC-8912/MSB

PROVISIONAL FIRE NO OBJECTION CERTIFICATE (PRE-CONSTRUCTION) - SAMPLE
Project: My Home Avatar (demo record) (High-Rise Residential Tower G+35 Floors, Height: 118.5m)
Applicant: My Home Group

STIPULATIONS & MANDATORY REQUIREMENTS:
- Minimum all-round clear drive-way of 12.00 meters for fire tender manoeuvrability.
- Two separate fire escape staircases with 2.0m width pressurized as per NBC Clause 4.4.2.4.
- Automatic sprinkler system coverage in all cellars, podiums, and residential units.
- Dedicated fire water sump capacity: 3,00,000 Litres underground + 50,000 Litres terrace overhead.
- Refuge areas designated at 7th, 14th, 21st, 28th, and 35th floors.

VALIDITY: Valid for a period of 5 years from issuance date for construction completion.
Status: Query Notice regarding refuge floor driveway access issued on 10-Nov-2026 (demo scenario).

Director General, TS Fire & Emergency Services (sample)
""",
        'ts_rera_reg_certificate_PRJ001.pdf': """TELANGANA REAL ESTATE REGULATORY AUTHORITY (TSRERA)
Hyderabad
REGISTRATION CERTIFICATE OF PROJECT [Section 5 of RERA Act, 2016] - SAMPLE

REGISTRATION NUMBER: DEMO-P02400005821
Valid From: 01-March-2025 To: 31-December-2029

1. This registration is granted to MY HOME GROUP for project:
   "MY HOME AVATAR" (demo record), at the demo site.
2. The promoter shall enter into an agreement for sale with allottees strictly adhering to Form-A.
3. 70% of realization collected from allottees shall be deposited in a Scheduled Bank RERA Escrow A/c:
   Account No: DEMO-ACCOUNT-0000 | IFSC: DEMO0000000
4. Quarterly Progress Reports (QPR) shall be submitted within 15 days of each quarter ending.

Secretary / Registrar, Telangana RERA (sample)
""",
        'aai_height_clearance_noc_PRJ001.pdf': """AIRPORTS AUTHORITY OF INDIA (AAI)
DIRECTORATE OF AERODROME SAFEGUARDS, RAJIV GANDHI INTL AIRPORT (RGIA), HYDERABAD
NOC Application No: DEMO-HYDE/SOUTH/B/84912
NOCAS Certificate No: DEMO-AAI/NOC/092

NO OBJECTION CERTIFICATE FOR HEIGHT CLEARANCE - SAMPLE
Project Site: demo site, Hyderabad
Coordinates: not applicable (demo)

1. Permissible Top Elevation: 685.50 meters Above Mean Sea Level (AMSL).
2. Site Elevation: 539.70 meters AMSL.
3. Maximum Permissible Building Height: 145.80 meters Above Ground Level (AGL) including parapet, lift machine room, overhead tank, and lightning arresters.
4. Aviation Obstacle warning lights shall be installed on top of all 4 towers as per ICAO Annex 14 standards.

General Manager (Aerodrome Safeguards), RGIA (sample)
""",
        'tspcb_cfe_order_PRJ003.pdf': """TELANGANA STATE POLLUTION CONTROL BOARD (TSPCB)
Hyderabad
CONSENT FOR ESTABLISHMENT (CFE) ORDER - RED CATEGORY - SAMPLE
Order No: DEMO-TSPCB/CFE/2025-1109

Sub: TSPCB - Consent for Establishment (CFE) under Section 25 of Water (P&CP) Act, 1974 and Section 21 of Air (P&CP) Act, 1981 - Issued - Reg.
Project: My Home Tridasa (demo record) (180 villa units).
Promoter: My Home Group

CONDITIONS PRECEDENT:
- Sewage Treatment Plant (STP) capacity: 150 KLD (MBBR Technology).
- Treated sewage shall be 100% recycled for flushing, landscaping and dual piping network.
- Organic Waste Converter (OWC) capacity: 400 Kg/day to be installed.
- Rainwater harvesting percolation pits: Minimum 24 Nos as per Central Ground Water Board norms.

Member Secretary, TSPCB (sample)
""",
        'hmwssb_water_sanction_PRJ002.pdf': """GOVT. OF TELANGANA — IRRIGATION & CAD DEPARTMENT
Hyderabad
Irrigation Clearance / Command-Area Feasibility - SAMPLE
Reference: DEMO-IRR/CAD/FEAS-7819

Project: My Home Bhooja (demo record)
Works: Tank-bund buffer and surplus-channel outfall.

SANCTION TERMS:
1. Feasibility sanctioned for irrigation-affected boundary works at the demo site.
2. Surplus-channel hydraulic design to be maintained as submitted.
3. Contribution charges received vide Challan No. DEMO-IRR-08129.

Chief Engineer, Irrigation & CAD (sample)
"""
    }

    os.makedirs(uploads_dir, exist_ok=True)
    for filename, content in sample_files.items():
        file_path = os.path.join(uploads_dir, filename)
        write = not os.path.exists(file_path)
        if not write:
            # Only a sample file written by an older seed (other branding) is refreshed; anything else is left alone.
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    existing = f.read(4000)
                write = any(marker in existing for marker in _OLD_SAMPLE_MARKERS) and 'DEMO DOCUMENT' not in existing
            except (OSError, UnicodeDecodeError):
                write = False
        if write:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(DEMO_BANNER + content)

def seed_database():
    """Populates the development database only. Refuses the existing database and any OneDrive path."""
    target = assert_seed_allowed()
    populate_sample_data(target, os.path.join(development_data_dir(), 'uploads'))
    print("Database successfully seeded with realistic Indian Real Estate statutory approval records!")

def populate_sample_data(db_path, uploads_dir):
    """Loads the sample dataset into db_path and writes the sample files into uploads_dir.

    This is the shared loader used by seed_database() (which adds the development-only
    guard) and by the verification tests (which pass an isolated temporary database).
    It still refuses the existing legal_approvals.db file and any OneDrive path.
    """
    db_path = os.path.abspath(db_path)
    reason = protected_database_reason(db_path)
    if reason:
        raise SystemExit(f'Refusing to load sample data: {reason}')
    init_db(db_path)
    create_sample_document_files(uploads_dir)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Login credentials survive a re-seed: remember them now, restore them after the users are reloaded.
    saved_credentials = cursor.execute(
        "SELECT id, username, password_hash FROM users WHERE username IS NOT NULL AND password_hash IS NOT NULL"
    ).fetchall()

    # Clear existing data to allow clean re-seeding
    cursor.execute("DELETE FROM auth_sessions")
    cursor.execute("DELETE FROM notification_reads")
    cursor.execute("DELETE FROM notification_dismissals")
    cursor.execute("DELETE FROM notification_unreads")
    cursor.execute("DELETE FROM notification_preferences")
    cursor.execute("DELETE FROM notification_runs")
    cursor.execute("DELETE FROM verified_deadlines")
    cursor.execute("DELETE FROM notifications")
    cursor.execute("DELETE FROM activity_logs")
    reset_audit_for_reseed(conn)   # the sample data below replaces what the audit history recorded
    cursor.execute("DELETE FROM documents")
    cursor.execute("DELETE FROM approvals")
    cursor.execute("DELETE FROM authorities")
    cursor.execute("DELETE FROM projects")
    cursor.execute("DELETE FROM users")

    # 1. Users
    users_data = [
        (1, 'Vikramaditya Sharma', 'vikram.sharma@myhomegroup.example', 'Legal Manager', 'Legal & Regulatory Compliance', 'VS', '+91 98490 12345'),
        (2, 'Pooja Nambiar', 'pooja.nambiar@myhomegroup.example', 'Legal Manager', 'Municipal & Statutory Sanctions', 'PN', '+91 97011 23456'),
        (3, 'Kiran Kumar Reddy', 'kiran.reddy@myhomegroup.example', 'Legal Executive', 'Statutory Approvals & Liaison', 'KR', '+91 96180 34567'),
        (4, 'Sneha Ananth', 'sneha.ananth@myhomegroup.example', 'Legal Executive', 'RERA & Environmental Compliance', 'SA', '+91 98481 45678'),
        (5, 'Sanjay Singhania', 'sanjay.singhania@myhomegroup.example', 'Legal Executive', 'Legal & Regulatory Compliance', 'SS', '+91 98200 56789')
    ]
    cursor.executemany("""
    INSERT INTO users (id, name, email, role, department, avatar, phone)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """, users_data)
    cursor.executemany("UPDATE users SET username = ?, password_hash = ? WHERE id = ?",
                       [(username, password_hash, user_id) for user_id, username, password_hash in saved_credentials])

    # 2. Authorities — only the seven canonical statutory bodies (see catalog.AUTHORITY_SEED).
    # Stable demo ids: 1 AAI, 2 IRRIGATION, 3 SEIAA, 4 FIRE, 5 HMDA, 6 TG_RERA, 7 TSPCB.
    authorities_data = [
        (i, code, name, short_name, description, jurisdiction, portal, email, phone, address)
        for i, (code, name, short_name, description, jurisdiction, portal, email, phone, address, _logo)
        in enumerate(AUTHORITY_SEED, start=1)
    ]
    cursor.executemany("""
    INSERT INTO authorities (id, code, name, short_name, description, jurisdiction, portal_name, contact_email, contact_phone, address)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, authorities_data)

    # 3. Projects
    # The names are My Home Group project names; everything else about each project (stage, dates, sizes,
    # RERA numbers, managers, descriptions) is invented demonstration data and says so.
    projects_data = [
        (1, 'PRJ-HYD-001', 'My Home Avatar', 'Hyderabad, Telangana',
         'Rajesh Kulkarni', '2024-03-01', '2028-12-31', 'Under Construction', 'DEMO-P02400005821',
         'Residential High-Rise', '1.85 Million Sq.Ft (demo)',
         'DEMO DATA. Sample high-rise residential record used to demonstrate statutory approval tracking: 4 towers, G+35 floors. Not official project information.'),

        (2, 'PRJ-HYD-002', 'My Home Bhooja', 'Hyderabad, Telangana',
         'Sunita Deshmukh', '2023-08-15', '2027-06-30', 'Under Construction', 'DEMO-P02400006190',
         'Commercial Tech Park', '2.80 Million Sq.Ft (demo)',
         'DEMO DATA. Sample commercial record used to demonstrate utility, pollution-control and occupancy approvals. Not official project information.'),

        (3, 'PRJ-HYD-003', 'My Home Tridasa', 'Hyderabad, Telangana',
         'Vikramaditya Rao', '2024-01-10', '2027-03-31', 'Statutory Clearance', 'DEMO-P02400004902',
         'Luxury Villa Community', '0.75 Million Sq.Ft (demo)',
         'DEMO DATA. Sample gated-community record used to demonstrate layout, land-conversion and environmental approvals. Not official project information.'),

        (4, 'PRJ-HYD-004', 'My Home Krishe', 'Hyderabad, Telangana',
         'Anita Cherian', '2024-09-01', '2029-04-30', 'Planning', 'Pending Application',
         'Mixed-Use Retail & Corporate', '1.40 Million Sq.Ft (demo)',
         'DEMO DATA. Sample early-stage record used to demonstrate drafts, pending documents and a rejected application. Not official project information.'),

        (5, 'PRJ-HYD-005', 'My Home Ankura', 'Hyderabad, Telangana',
         'Ramesh Varma', '2023-02-01', '2028-09-30', 'Finishing Stage', 'DEMO-P02400008244',
         'Integrated Township', '3.20 Million Sq.Ft (demo)',
         'DEMO DATA. Sample late-stage record used to demonstrate expiry, renewal and occupancy approvals. Not official project information.'),

        (6, 'PRJ-HYD-006', 'My Home Mangala', 'Hyderabad, Telangana',
         'Meera Joshi', '2026-06-01', '2030-03-31', 'Planning', 'Pending Application',
         'Residential High-Rise', '1.10 Million Sq.Ft (demo)',
         'DEMO DATA. Sample new project with no approvals registered yet. Not official project information.')
    ]
    cursor.executemany("""
    INSERT INTO projects (id, code, name, location, project_manager, start_date, estimated_completion, status, rera_number, project_type, total_builtup_area, description)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, projects_data)

    # Location access: every sample project is in Hyderabad. Managers hold both cities; executives
    # only Hyderabad (access is fail-closed, so users without a city would see nothing).
    from locations import grant_cities
    cursor.execute("DELETE FROM user_locations")
    conn.row_factory = sqlite3.Row
    for user_id, _name, _email, role, *_rest in users_data:
        grant_cities(conn, user_id, ('HYDERABAD', 'BANGALORE') if role == 'Legal Manager' else ('HYDERABAD',))
    conn.row_factory = None

    # 4. Statutory Approvals — authority_id values map to the seven canonical ids above.
    # Dates relative to current date (2026-11-18)
    # Statuses: 'Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required', 'Approved', 'Rejected', 'Expired'
    approvals_data = [
        # PRJ 1: My Home Avatar
        (1, 'LGL-2026-001', 1, 4, 'Fire NOC', 'Fire Services',
         'DEMO-TS-FIRE-2025-NOC-8912', '2025-06-15', 'Clarification Required', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-05', '2026-11-25', '2030-06-14', 1, '2030-03-15', 'Critical',
         'Authority issued Shortfall Query Notice on 10-Nov-2026 regarding 12m perimeter driveway clearance at Tower-2 and staircase pressurization fans. Reply drafted and awaiting technical sign-off.',
         'Pending Review', 2, 'Pooja Nambiar', 'Architectural revision of driveway layout verified. Ready for upload after CFO sign-off.', 75000.0, 'CHL-FIRE-8912-A'),

        (2, 'LGL-2026-002', 1, 1, 'NOC for Height Clearance', 'AAI',
         'DEMO-AAI/NOC/2025/HYD/092', '2024-11-04', 'Approved', 4, 'Sneha Ananth', 'Vikramaditya Sharma',
         '2025-02-15', '2025-03-31', '2033-02-28', 1, '2032-11-30', 'High',
         'Height clearance NOC accorded for maximum top elevation 685.50m AMSL (145.8m AGL) covering all 4 towers and overhead structures.',
         'Review Approved', 2, 'Pooja Nambiar', 'Clearance order archived in repository.', 125000.0, 'CHL-AAI-092-B'),

        (3, 'LGL-2026-003', 1, 6, 'RERA Registration', 'Telangana RERA',
         'DEMO-P02400005821', '2025-01-10', 'Approved', 4, 'Sneha Ananth', 'Vikramaditya Sharma',
         '2025-03-01', '2025-04-15', '2029-12-31', 1, '2029-09-30', 'High',
         'Project registration certificate issued. 70% Escrow Account linked with a scheduled bank (demo). QPR filings up-to-date.',
         'Review Approved', 2, 'Pooja Nambiar', 'Certificate received and handed over to marketing compliance.', 250000.0, 'CHL-RERA-5821'),

        (4, 'LGL-2026-004', 1, 5, 'Building Permit', 'HMDA Planning',
         'DEMO-HMDA/MSB/PLN/2026/104', '2026-10-14', 'Under Review', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-10', '2026-12-20', '2027-12-10', 0, None, 'Medium',
         'Site inspection conducted by HMDA Planning Section Officers on 05-Nov-2026. Setback measurements submitted, awaiting final sign-off.',
         'None', None, None, None, 45000.0, 'CHL-HMDA-104'),

        (5, 'LGL-2026-005', 1, 5, 'Building Permit', 'HMDA Planning',
         'DEMO-HMDA/DEV/PLG/2025/0892', '2024-09-20', 'Approved', 2, 'Pooja Nambiar', 'Vikramaditya Sharma',
         '2025-01-15', '2025-01-31', '2029-01-14', 1, '2028-10-15', 'High',
         'Full technical sanction accorded for 4 Towers G+35 floors with Premium FSI 4.25 sanctioned under TS-bPASS.',
         'Review Approved', 1, 'Vikramaditya Sharma', 'Sanction order active and in compliance.', 480000.0, 'CHL-HMDA-0892'),

        # PRJ 2: My Home Bhooja
        (6, 'LGL-2026-006', 2, 7, 'Consent for Establishment (Expansion)', 'TSPCB',
         'DEMO-TSPCB/CFE/RO-HYD/2026/410', '2026-10-25', 'Ready for Submission', 4, 'Sneha Ananth', 'Pooja Nambiar',
         '2027-01-15', '2026-11-30', '2031-12-31', 1, '2031-09-30', 'Critical',
         'All laboratory testing reports for 300 KLD MBBR STP effluent and DG stack emission acoustics compiled. Final inspection scheduled.',
         'Review Approved', 2, 'Pooja Nambiar', 'Documentation verified. Legal executive approved for TS-OCMMS submission.', 180000.0, 'CHL-TSPCB-410'),

        (7, 'LGL-2026-007', 2, 2, 'Irrigation Approval', 'Irrigation & CAD',
         'DEMO-IRR/CAD/FEAS-7819', '2025-04-12', 'Approved', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2025-06-20', '2025-07-15', '2030-06-19', 1, '2030-03-19', 'Medium',
         'Irrigation & CAD clearance for canal command-area works and storm-water outfall tying into the project boundary.',
         'Review Approved', 2, 'Pooja Nambiar', 'Agreement executed.', 1425000.0, 'CHL-IRR-7819'),

        (8, 'LGL-2026-008', 2, 2, 'Irrigation Approval', 'Irrigation & CAD',
         'DEMO-IRR/CAD/CMD/2026/092', '2026-08-10', 'Submitted', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-15', '2026-11-20', '2028-08-10', 0, None, 'Critical',
         'Official statutory deadline 20-Nov-2026 approaching! Application submitted for tank-bund buffer and surplus-weir realignment NOC.',
         'None', None, None, None, 950000.0, 'CHL-IRR-092'),

        (9, 'LGL-2026-009', 2, 5, 'Building Permit', 'HMDA Planning',
         'DEMO-HMDA/OC/TP/2026/782', '2026-09-05', 'Clarification Required', 2, 'Pooja Nambiar', 'Vikramaditya Sharma',
         '2026-11-28', '2026-11-15', '2036-11-15', 0, None, 'Critical',
         'OVERDUE! Official deadline passed on 15-Nov-2026. HMDA Planning team raised query regarding vehicular parking mechanical stack clearance certificate.',
         'Pending Review', 1, 'Vikramaditya Sharma', 'Parking consultant test certificate required immediately.', 320000.0, 'CHL-HMDA-OC-782'),

        # PRJ 3: My Home Tridasa
        (10, 'LGL-2026-010', 3, 7, 'Consent for Establishment (Expansion)', 'TSPCB',
         'DEMO-TSPCB/CFE/RO-RCP/2025-1109', '2024-10-18', 'Approved', 4, 'Sneha Ananth', 'Vikramaditya Sharma',
         '2025-01-22', '2025-02-15', '2030-01-21', 1, '2029-10-21', 'High',
         'CFE issued for 180 triplex residential villas with 150 KLD MBBR STP and organic waste composting facility.',
         'Review Approved', 2, 'Pooja Nambiar', 'CFE compliance condition checklist drafted.', 210000.0, 'CHL-TSPCB-1109'),

        (11, 'LGL-2026-011', 3, 3, 'SEIAA Approval', 'SEIAA',
         'DEMO-SEIAA/TS/NALA-EC/2024-3491', '2024-04-10', 'Approved', 3, 'Kiran Kumar Reddy', 'Vikramaditya Sharma',
         '2024-07-28', '2024-08-30', '2099-12-31', 0, None, 'High',
         'SEIAA environmental clearance covering the 32-acre villa community footprint under the EIA Notification.',
         'Review Approved', 1, 'Vikramaditya Sharma', 'EC conditions tracked in compliance register.', 1640000.0, 'CHL-SEIAA-3491'),

        (12, 'LGL-2026-012', 3, 5, 'Building Permit', 'HMDA Planning',
         'DEMO-HMDA/LAYOUT/2025/3912', '2025-02-14', 'Approved', 2, 'Pooja Nambiar', 'Vikramaditya Sharma',
         '2025-06-18', '2025-07-01', '2030-06-17', 1, '2030-03-17', 'High',
         'Layout sanction order released with 10% open space mortgage release deed registered in favour of Metropolitan Commissioner.',
         'Review Approved', 1, 'Vikramaditya Sharma', 'Registered mortgage deed on file.', 840000.0, 'CHL-HMDA-3912'),

        (13, 'LGL-2026-013', 3, 6, 'RERA Registration', 'Telangana RERA',
         'DEMO-RERA/QPR/P02400004902/2026-Q3', '2026-10-05', 'Under Review', 4, 'Sneha Ananth', 'Pooja Nambiar',
         '2026-11-26', '2026-11-22', '2027-01-15', 0, None, 'High',
         'Architectural progress certificate (Form 1) and Engineer progress certificate (Form 2) uploaded. CA certificate (Form 3) under verification by RERA scrutiny cell.',
         'None', None, None, None, 15000.0, 'CHL-RERA-QPR3'),

        # PRJ 4: My Home Krishe
        (14, 'LGL-2026-014', 4, 2, 'Irrigation Approval', 'Irrigation & CAD',
         'DEMO-IRR/CAD/FEAS-2026-551', '2026-11-02', 'Documents Pending', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-28', '2026-12-15', '2028-12-28', 0, None, 'Medium',
         'Command-area hydraulic calculations submitted. Pending irrigation cross-drainage drawings signed by chartered engineer.',
         'Changes Requested', 2, 'Pooja Nambiar', 'Consultants to provide revised canal-crossing drawings.', 25000.0, 'CHL-IRR-551'),

        (15, 'LGL-2026-015', 4, 5, 'Building Permit', 'HMDA Planning',
         'DEMO-HMDA-COMM-ZON-2026-189', '2026-09-12', 'Submitted', 2, 'Pooja Nambiar', 'Vikramaditya Sharma',
         '2026-12-18', '2026-12-05', '2028-12-18', 0, None, 'High',
         'Application filed for change of land use and commercial zoning clearance along Outer Ring Road Growth Corridor (ORR-GC).',
         'None', None, None, None, 350000.0, 'CHL-HMDA-189'),

        (16, 'LGL-2026-016', 4, 4, 'Fire NOC', 'Fire Services',
         'DEMO-TS-FIRE-COM-2026-4412', '2026-07-20', 'Rejected', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-10-15', '2026-09-30', '2027-09-30', 0, None, 'Critical',
         'Application returned with rejection remarks citing insufficiency of egress staircases in multiplex auditorium zone (screen 4 & 5). Revised MEP drawings being prepared for re-submission.',
         'Changes Requested', 2, 'Pooja Nambiar', 'Joint meeting held with chief fire consultant. Re-filing under progress.', 110000.0, 'CHL-FIRE-REJ'),

        (17, 'LGL-2026-017', 4, 6, 'RERA Registration', 'Telangana RERA',
         'DEMO-RERA-APPL-2026-9021', None, 'Draft', 4, 'Sneha Ananth', 'Pooja Nambiar',
         '2027-01-30', '2027-02-15', '2030-12-31', 1, '2030-09-30', 'High',
         'Drafting RERA prospectus and title search affidavit. Awaiting final HMDA sanction order before formal submission.',
         'None', None, None, None, 0.0, None),

        # PRJ 5: My Home Ankura
        (18, 'LGL-2026-018', 5, 4, 'Fire NOC', 'Fire Services',
         'DEMO-TS-FIRE-2023-NOC-3109', '2023-08-10', 'Expired', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2023-10-15', '2023-11-01', '2026-10-14', 1, '2026-09-15', 'Critical',
         'EXPIRED ON 14-OCT-2026! Three-year provisional Fire NOC period lapsed. Renewal application drafted and site inspection fee challan generated. Urgent follow-up required.',
         'Pending Review', 2, 'Pooja Nambiar', 'Expedited renewal application prioritized.', 90000.0, 'CHL-FIRE-EXP'),

        (19, 'LGL-2026-019', 5, 5, 'Building Permit', 'HMDA Planning',
         'DEMO-HMDA/OC/TOWNSHIP/2026/012', '2026-10-01', 'Under Review', 2, 'Pooja Nambiar', 'Vikramaditya Sharma',
         '2026-12-01', '2026-11-28', '2036-12-01', 0, None, 'High',
         'Joint inspection by HMDA Planning and Executive Engineer completed on 08-Nov-2026. Handover clearance file sent for final signature.',
         'Review Approved', 1, 'Vikramaditya Sharma', 'Pending Metropolitan Commissioner sign-off.', 520000.0, 'CHL-HMDA-OC012'),

        (20, 'LGL-2026-020', 5, 3, 'SEIAA Approval', 'SEIAA',
         'DEMO-SEIAA/TS/EC-EXT/2026-88', '2026-08-18', 'Submitted', 4, 'Sneha Ananth', 'Pooja Nambiar',
         '2026-12-22', '2026-12-05', '2031-12-22', 1, '2031-09-22', 'Medium',
         'Application for 5-year extension of Environmental Clearance under EIA Notification 2006 submitted before State Expert Appraisal Committee (SEAC).',
         'None', None, None, None, 275000.0, 'CHL-EC-EXT88'),

        # Additional diverse records across projects
        (21, 'LGL-2026-021', 1, 2, 'Irrigation Approval', 'Irrigation & CAD',
         'DEMO-IRR/CAD-2024-819', '2024-05-10', 'Approved', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2024-06-25', '2024-07-10', '2028-12-31', 0, None, 'Low',
         'Temporary construction-stage irrigation diversion and silt-trap clearance accorded.',
         'Review Approved', 2, 'Pooja Nambiar', 'Commissioning report archived.', 115000.0, 'CHL-IRR-PWR1'),

        (22, 'LGL-2026-022', 3, 4, 'Fire NOC', 'Fire Services',
         'DEMO-TS-FIRE-VILLA-2025-771', '2025-05-18', 'Approved', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2025-07-12', '2025-08-01', '2030-07-11', 1, '2030-04-11', 'Medium',
         'Fire safety clearance accorded for 45,000 sq.ft clubhouse with external hydrant network and automatic hose reels.',
         'Review Approved', 2, 'Pooja Nambiar', 'NOC letter attached.', 45000.0, 'CHL-FIRE-CLUB'),

        (23, 'LGL-2026-023', 5, 5, 'Building Permit', 'HMDA Planning',
         'DEMO-HMDA-BOUND-2026-44', '2026-11-05', 'Documents Pending', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-30', '2027-01-15', '2028-12-30', 0, None, 'Low',
         'Boundary demarcation sketches pending upload.',
         'None', None, None, None, 18000.0, 'CHL-HMDA-B44'),

        (24, 'LGL-2026-024', 2, 1, 'NOC for Height Clearance', 'AAI',
         'DEMO-AAI-HELI-HYD-2026-19', '2026-10-10', 'Under Review', 4, 'Sneha Ananth', 'Vikramaditya Sharma',
         '2026-12-18', '2026-11-28', '2034-10-10', 0, None, 'High',
         'Specialized aeronautical study report submitted for emergency medical rooftop helipad at My Home Bhooja Tower-A.',
         'Pending Review', 1, 'Vikramaditya Sharma', 'Aviation consultant review in progress.', 350000.0, 'CHL-AAI-HELI'),

        (25, 'LGL-2026-025', 1, 2, 'Irrigation Approval', 'Irrigation & CAD',
         'DEMO-IRR/CAD-SEW-2026-901', '2026-11-12', 'Ready for Submission', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-25', '2026-11-26', '2031-12-25', 1, '2031-09-25', 'Critical',
         'Official deadline 26-Nov-2026 (7 days remaining)! Complete hydraulic calculation and surplus-channel tie-in drawings finalized.',
         'Review Approved', 2, 'Pooja Nambiar', 'Ready for formal submission to Irrigation & CAD.', 210000.0, 'CHL-IRR-901')
    ]
    cursor.executemany("""
    INSERT INTO approvals (
        id, approval_code, project_id, authority_id, approval_type, authority_name,
        reference_number, submission_date, current_status, assigned_to_id, assigned_to_name, assigned_by_name,
        expected_approval_date, official_deadline, validity_expiry_date, renewal_required, renewal_due_date, priority,
        remarks, internal_review_status, internal_reviewer_id, internal_reviewer_name, internal_review_comments, fee_amount, challan_number
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, approvals_data)

    # 5. Documents (authority_name matches the linked approval's canonical short name)
    documents_data = [
        (1, 'DOC-2026-001', 'HMDA Sanction', 1, 5, 'HMDA Planning',
         'Approval Letters', 'PDF', 'hmda_layout_sanction_PRJ001.pdf', '3.8 MB', 'v1.0',
         'Pooja Nambiar', '2025-01-16 10:30:00', 'Verified', 'Vikramaditya Sharma', '2025-01-18 14:00:00', 'Sanction conditions verified against Master Plan 2031.'),

        (2, 'DOC-2026-002', 'Fire NOC', 1, 1, 'Fire Services',
         'NOCs', 'PDF', 'fire_noc_provisional_PRJ001.pdf', '2.4 MB', 'v1.0',
         'Kiran Kumar Reddy', '2025-06-16 11:15:00', 'Verified', 'Pooja Nambiar', '2025-06-17 09:45:00', 'Provisional NOC verified. Fire driveway query noted.'),

        (3, 'DOC-2026-003', 'RERA Certificate', 1, 3, 'Telangana RERA',
         'Registration Certificates', 'PDF', 'ts_rera_reg_certificate_PRJ001.pdf', '1.9 MB', 'v1.0',
         'Sneha Ananth', '2025-03-02 16:20:00', 'Verified', 'Vikramaditya Sharma', '2025-03-03 11:30:00', 'Escrow account verification confirmed with the bank (demo).'),

        (4, 'DOC-2026-004', 'AAI Height NOC', 1, 2, 'AAI',
         'NOCs', 'PDF', 'aai_height_clearance_noc_PRJ001.pdf', '1.2 MB', 'v1.0',
         'Sneha Ananth', '2025-02-16 14:10:00', 'Verified', 'Pooja Nambiar', '2025-02-17 10:00:00', 'AMSL coordinates verified against Survey of India benchmark.'),

        (5, 'DOC-2026-005', 'TSPCB CFE', 3, 10, 'TSPCB',
         'Approval Letters', 'PDF', 'tspcb_cfe_order_PRJ003.pdf', '4.1 MB', 'v1.0',
         'Sneha Ananth', '2025-01-23 15:45:00', 'Verified', 'Pooja Nambiar', '2025-01-24 16:30:00', '150 KLD STP conditions accepted.'),

        (6, 'DOC-2026-006', 'Irrigation Sanction', 2, 7, 'Irrigation & CAD',
         'Approval Letters', 'PDF', 'hmwssb_water_sanction_PRJ002.pdf', '2.7 MB', 'v1.0',
         'Kiran Kumar Reddy', '2025-06-21 12:00:00', 'Verified', 'Pooja Nambiar', '2025-06-22 10:15:00', 'Canal outfall contribution fee receipt attached.'),

        (7, 'DOC-2026-007', 'SEIAA EC', 3, 11, 'SEIAA',
         'Supporting Documents', 'PDF', 'hmda_layout_sanction_PRJ001.pdf', '5.2 MB', 'v1.0',
         'Kiran Kumar Reddy', '2024-07-29 11:00:00', 'Verified', 'Vikramaditya Sharma', '2024-07-30 09:30:00', 'EC conditions entered in compliance register.'),

        (8, 'DOC-2026-008', 'Fire Clarification', 1, 1, 'Fire Services',
         'Application Forms', 'PDF', 'fire_noc_provisional_PRJ001.pdf', '3.1 MB', 'v1.2',
         'Kiran Kumar Reddy', '2026-11-12 17:30:00', 'Pending', None, None, 'Revised 12m clear driveway drawings attached for review.'),

        (9, 'DOC-2026-009', 'Setback Survey', 1, 4, 'HMDA Planning',
         'Building Plans', 'DWG', 'hmda_layout_sanction_PRJ001.pdf', '6.5 MB', 'v2.0',
         'Kiran Kumar Reddy', '2026-10-15 10:00:00', 'Pending', None, None, 'Licensed Surveyor signed plinth level drawing.'),

        (10, 'DOC-2026-010', 'TSPCB Dossier', 2, 6, 'TSPCB',
         'Application Forms', 'PDF', 'tspcb_cfe_order_PRJ003.pdf', '8.4 MB', 'v1.0',
         'Sneha Ananth', '2026-10-26 14:30:00', 'Verified', 'Pooja Nambiar', '2026-10-27 11:00:00', 'NABL accredited lab reports included.'),

        (11, 'DOC-2026-011', 'Drainage Drawings', 2, 8, 'Irrigation & CAD',
         'Building Plans', 'PDF', 'hmwssb_water_sanction_PRJ002.pdf', '4.2 MB', 'v1.1',
         'Kiran Kumar Reddy', '2026-08-11 15:00:00', 'Verified', 'Pooja Nambiar', '2026-08-12 10:00:00', 'Chartered engineer endorsed.'),

        (12, 'DOC-2026-012', 'Parking Affidavit', 2, 9, 'HMDA Planning',
         'Supporting Documents', 'PDF', 'hmda_layout_sanction_PRJ001.pdf', '1.8 MB', 'v1.0',
         'Pooja Nambiar', '2026-09-06 16:00:00', 'Pending', None, None, 'Under verification by HMDA Planning.'),

        (13, 'DOC-2026-013', 'RERA Form-3', 3, 13, 'Telangana RERA',
         'Supporting Documents', 'PDF', 'ts_rera_reg_certificate_PRJ001.pdf', '2.2 MB', 'v1.0',
         'Sneha Ananth', '2026-10-06 12:30:00', 'Verified', 'Pooja Nambiar', '2026-10-07 14:00:00', 'Escrow account withdrawals audit verified.'),

        (14, 'DOC-2026-014', 'Exit Plan', 4, 16, 'Fire Services',
         'Building Plans', 'PDF', 'fire_noc_provisional_PRJ001.pdf', '7.1 MB', 'v2.1',
         'Kiran Kumar Reddy', '2026-10-20 11:20:00', 'Pending', None, None, 'Re-designed emergency evacuation stairways following initial rejection.'),

        (15, 'DOC-2026-015', 'Fire Renewal', 5, 18, 'Fire Services',
         'Renewal Documents', 'PDF', 'fire_noc_provisional_PRJ001.pdf', '3.5 MB', 'v1.0',
         'Kiran Kumar Reddy', '2026-10-18 16:45:00', 'Pending', None, None, 'Renewal dossier prepared for submission with treasury challan.')
    ]
    cursor.executemany("""
    INSERT INTO documents (
        id, document_code, title, project_id, approval_id, authority_name, category,
        document_type, file_path, file_size, version, uploaded_by, upload_date,
        verification_status, verified_by, verification_date, verification_remarks
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, documents_data)

    # 6. Activity Logs (Audit Trail)
    activity_data = [
        (1, 1, 1, 'Pooja Nambiar', 'Legal Manager', 'STATUS_CHANGE',
         'Status updated from "Under Review" to "Clarification Required" following receipt of Fire Department Shortfall Notice.', 'Under Review', 'Clarification Required', '2026-11-10 11:45:00'),
        
        (2, 1, 1, 'Kiran Kumar Reddy', 'Legal Executive', 'REMARK_ADDED',
         'Conducted site inspection with MEP consultant. Clarified that 12m clear driveway will be preserved by shifting transformer yard.', None, None, '2026-11-11 16:20:00'),
        
        (3, 1, 1, 'Kiran Kumar Reddy', 'Legal Executive', 'DOCUMENT_UPLOAD',
         'Uploaded document: Fire Clarification (v1.2).', None, 'DOC-2026-008', '2026-11-12 17:30:00'),
        
        (4, 9, 2, 'Vikramaditya Sharma', 'Legal Manager', 'DEADLINE_UPDATED',
         'Marked official deadline as OVERDUE. Instructed Legal Manager Pooja Nambiar to take urgent hearing with HMDA Planning.', '2026-11-15', 'OVERDUE', '2026-11-16 09:30:00'),

        (5, 6, 2, 'Pooja Nambiar', 'Legal Manager', 'STATUS_CHANGE',
         'Status moved to "Ready for Submission" after verifying comprehensive STP lab tests and acoustic enclosure reports.', 'Documents Pending', 'Ready for Submission', '2026-11-14 15:10:00'),

        (6, 18, 5, 'Kiran Kumar Reddy', 'Legal Executive', 'STATUS_CHANGE',
         'Flagged approval record as EXPIRED. Provisional Fire NOC passed 3-year term on 14-Oct-2026.', 'Approved', 'Expired', '2026-10-15 10:00:00'),

        (7, 25, 1, 'Kiran Kumar Reddy', 'Legal Executive', 'ASSIGNMENT',
         'Approval request assigned to Kiran Kumar Reddy by Pooja Nambiar with High priority deadline 26-Nov-2026.', 'Unassigned', 'Kiran Kumar Reddy', '2026-11-12 09:15:00'),

        (8, 8, 2, 'Pooja Nambiar', 'Legal Manager', 'DEADLINE_UPDATED',
         'Verified regulatory deadline 20-Nov-2026 entered based on Irrigation & CAD statutory review timeline.', '2026-11-30', '2026-11-20', '2026-11-13 14:00:00'),

        (9, 16, 4, 'Pooja Nambiar', 'Legal Manager', 'INTERNAL_REVIEW',
         'Internal technical review completed on revised multiplex egress stairs. Changes requested to increase door width from 1.5m to 2.0m.', 'Pending Review', 'Changes Requested', '2026-11-08 12:00:00'),

        (10, 3, 1, 'Vikramaditya Sharma', 'Legal Manager', 'RECORD_CREATED',
         'Initial statutory approval record registered for Telangana RERA Project Registration under Section 5.', None, 'LGL-2026-003', '2025-01-10 10:00:00')
    ]
    cursor.executemany("""
    INSERT INTO activity_logs (id, approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, activity_data)

    # 7. Notifications
    notifications_data = [
        (1, 'URGENT: Fire NOC Shortfall Query Pending', 'My Home Avatar: DEMO-TS-FIRE-2025-NOC-8912 requires clarification reply by 25-Nov-2026 (7 days remaining).', 'URGENT', 1, 1, 0, '2026-11-18 09:00:00'),
        (2, 'OVERDUE: HMDA Building Permit Tower-A', 'My Home Bhooja: Official deadline passed on 15-Nov-2026. Follow-up required immediately with HMDA Planning.', 'URGENT', 9, 2, 0, '2026-11-18 08:30:00'),
        (3, 'UPCOMING DEADLINE: Irrigation & CAD Clearance', 'My Home Bhooja: Statutory review deadline on 20-Nov-2026 (2 days remaining).', 'WARNING', 8, 2, 0, '2026-11-18 08:00:00'),
        (4, 'CERTIFICATE EXPIRED: Fire NOC Phase-1', 'My Home Ankura: Provisional Fire NOC expired on 14-Oct-2026. Renewal filing pending.', 'WARNING', 18, 5, 0, '2026-11-17 14:00:00'),
        (5, 'ACTION REQUIRED: Irrigation Surplus-Channel Tie-in', 'My Home Avatar: Official submission deadline on 26-Nov-2026. File ready for dispatch.', 'INFO', 25, 1, 0, '2026-11-16 11:00:00'),
        (6, 'INTERNAL REVIEW COMPLETED: TSPCB CFE Expansion', 'My Home Bhooja: Legal Manager Pooja Nambiar marked application Ready for Submission.', 'SUCCESS', 6, 2, 1, '2026-11-15 16:30:00')
    ]
    cursor.executemany("""
    INSERT INTO notifications (id, title, message, type, approval_id, project_id, is_read, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, notifications_data)

    # 8. Verified Deadlines (Section 6 Requirement)
    verified_deadlines_data = [
        (1, 1, 'DEMO - Telangana Fire Services Act 1999, Section 13(2) & Rules - 15-Day Shortfall Cure Period', 'Pooja Nambiar', '2026-11-10', '2026-11-25', 'Statutory response notice issued by DG Fire Services granting 15 calendar days to furnish amended site drawings.'),
        (2, 8, 'DEMO - Irrigation & CAD Department review charter - 60-Day SLA', 'Kiran Kumar Reddy', '2026-08-10', '2026-11-20', 'Mandatory time limit for Irrigation & CAD to convey technical sanction on tank-bund / surplus-weir works.'),
        (3, 9, 'DEMO - TS-bPASS Act 2020, Section 7 - Mandatory 21-Day Period for Building Permit Disposal', 'Pooja Nambiar', '2026-09-05', '2026-11-15', 'Statutory 21-day timeline from date of joint physical inspection for issuance of building permit / occupancy clearance.'),
        (4, 25, 'DEMO - Irrigation & CAD Form-IV Technical Sanction Period', 'Kiran Kumar Reddy', '2026-11-12', '2026-11-26', 'Official submission window for surplus-channel tie-in before monsoon works embargo.')
    ]
    cursor.executemany("""
    INSERT INTO verified_deadlines (id, approval_id, statutory_act_reference, entered_by, entered_date, verified_deadline_date, regulatory_notes)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """, verified_deadlines_data)

    conn.commit()
    conn.close()

if __name__ == '__main__':
    seed_database()
