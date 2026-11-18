"""
Database seed script with realistic Indian real estate statutory approvals data.
Fills projects, authorities, users, statutory approvals, documents, activity logs, and notifications.
"""
import os
import sqlite3
from datetime import datetime, timedelta
from database import DB_PATH, init_db

# Create uploads directory if not exists
UPLOADS_DIR = os.path.join(os.path.dirname(__file__), 'uploads')
os.makedirs(UPLOADS_DIR, exist_ok=True)

def create_sample_document_files():
    """Generates realistic sample document files in uploads/."""
    sample_files = {
        'hmda_layout_sanction_PRJ001.pdf': """HYDERABAD METROPOLITAN DEVELOPMENT AUTHORITY (HMDA)
PLANNING & URBAN DEVELOPMENT DIVISION, HYDERABAD, TELANGANA
File No: HMDA/DEV/PLG/2025/0892 | Technical Sanction Order No: 4421/2025
Project: Pride Skyview Residences (Financial District, Gachibowli)
Applicant: Pride Infrastructure & Developers Pvt. Ltd.

SANCTION ORDER & MASTER PLAN CLEARANCE
1. The technical sanction is hereby accorded for multi-storeyed residential development comprising 4 Towers (Stilt + 4 Cellars + Ground + 35 Floors) on Survey Nos. 104, 105, 108 of Nanakramguda / Gachibowli Village.
2. Subject to strict adherence to Hyderabad Metropolitan Development Authority Building Rules, 2012, and NBC 2016 Part-IV.
3. Floor Space Index (FSI) sanctioned: Premium FSI 4.25 under TS-bPASS guidelines.

Authorized Signatory,
Metropolitan Commissioner, HMDA
Date of Sanction: 15-Jan-2025 | Digital Signature Verified: SHA-256
""",
        'fire_noc_provisional_PRJ001.pdf': """TELANGANA STATE DISASTER RESPONSE AND FIRE SERVICES DEPARTMENT
Office of the Director General, State Fire Service Headquarters, Hyderabad
NOC File Reference: TS-FIRE-2025-NOC-8912/MSB

PROVISIONAL FIRE NO OBJECTION CERTIFICATE (PRE-CONSTRUCTION)
Project: Pride Skyview Residences, Gachibowli (High-Rise Residential Tower G+35 Floors, Height: 118.5m)
Applicant: Pride Infrastructure & Developers Pvt. Ltd.

STIPULATIONS & MANDATORY REQUIREMENTS:
- Minimum all-round clear drive-way of 12.00 meters for fire tender manoeuvrability.
- Two separate fire escape staircases with 2.0m width pressurized as per NBC Clause 4.4.2.4.
- Automatic sprinkler system coverage in all cellars, podiums, and residential units.
- Dedicated fire water sump capacity: 3,00,000 Litres underground + 50,000 Litres terrace overhead.
- Refuge areas designated at 7th, 14th, 21st, 28th, and 35th floors.

VALIDITY: Valid for a period of 5 years from issuance date for construction completion.
Status: Query Notice regarding refuge floor driveway access issued on 10-Nov-2026.

Director General, TS Fire & Emergency Services
""",
        'ts_rera_reg_certificate_PRJ001.pdf': """TELANGANA REAL ESTATE REGULATORY AUTHORITY (TSRERA)
Chikkadpally, Hyderabad - 500020
REGISTRATION CERTIFICATE OF PROJECT [Section 5 of RERA Act, 2016]

REGISTRATION NUMBER: P02400005821
Valid From: 01-March-2025 To: 31-December-2029

1. This registration is granted to PRIDE INFRASTRUCTURE & DEVELOPERS PVT. LTD. for project:
   "PRIDE SKYVIEW RESIDENCES", located at Sy Nos. 104/A, Financial District, Serilingampally Mandal.
2. The promoter shall enter into an agreement for sale with allottees strictly adhering to Form-A.
3. 70% of realization collected from allottees shall be deposited in Scheduled Bank RERA Escrow A/c:
   Account No: 981102938471 | IFSC: HDFC0000045 (HDFC Bank, Gachibowli Branch).
4. Quarterly Progress Reports (QPR) shall be submitted within 15 days of each quarter ending.

Secretary / Registrar, Telangana RERA
Official Seal & Hologram Verified
""",
        'aai_height_clearance_noc_PRJ001.pdf': """AIRPORTS AUTHORITY OF INDIA (AAI)
DIRECTORATE OF AERODROME SAFEGUARDS, RAJIV GANDHI INTL AIRPORT (RGIA), HYDERABAD
NOC Application No: HYDE/SOUTH/B/041124/84912
NOCAS Certificate No: AAI/NOC/2025/HYD/092

NO OBJECTION CERTIFICATE FOR HEIGHT CLEARANCE
Project Site: Survey Nos. 104, 105, Nanakramguda, Hyderabad
Coordinates: 17°24'55.2"N 78°20'42.1"E

1. Permissible Top Elevation: 685.50 meters Above Mean Sea Level (AMSL).
2. Site Elevation: 539.70 meters AMSL.
3. Maximum Permissible Building Height: 145.80 meters Above Ground Level (AGL) including parapet, lift machine room, overhead tank, and lightning arresters.
4. Aviation Obstacle warning lights shall be installed on top of all 4 towers as per ICAO Annex 14 standards.

General Manager (Aerodrome Safeguards), RGIA
""",
        'tspcb_cfe_order_PRJ003.pdf': """TELANGANA STATE POLLUTION CONTROL BOARD (TSPCB)
Paryavaran Bhavan, A-3, I.E., Sanathnagar, Hyderabad - 500 018
CONSENT FOR ESTABLISHMENT (CFE) ORDER - RED CATEGORY
Order No: TSPCB/CFE/RO-RCP/2025-1109

Sub: TSPCB - Consent for Establishment (CFE) under Section 25 of Water (P&CP) Act, 1974 and Section 21 of Air (P&CP) Act, 1981 - Issued - Reg.
Project: Emerald Meadows Luxury Villas (180 Units), Tellapur, Sanga Reddy District.
Promoter: Pride Infrastructure & Developers Pvt. Ltd.

CONDITIONS PRECEDENT:
- Sewage Treatment Plant (STP) capacity: 150 KLD (MBBR Technology).
- Treated sewage shall be 100% recycled for flushing, landscaping and dual piping network.
- Organic Waste Converter (OWC) capacity: 400 Kg/day to be installed.
- Rainwater harvesting percolation pits: Minimum 24 Nos as per Central Ground Water Board norms.

Member Secretary, TSPCB
""",
        'hmwssb_water_sanction_PRJ002.pdf': """HYDERABAD METROPOLITAN WATER SUPPLY & SEWERAGE BOARD (HMWSSB)
Khairatabad, Hyderabad - 500 004
Technical Feasibility & Pipeline Connectivity Sanction
Reference: HMWSSB/CGM(E)/D-VI/FEAS-7819/2025

Project: Horizon Cyber Park SEZ (HITEC City Phase-II)
Water Demand Assessment: 450 Kilo Litres per Day (KLD).

SANCTION & CONNECTION TERMS:
1. Feasibility sanctioned from 600mm dia Krishna Drinking Water Phase-III Trunk Main at Madhapur Ring.
2. Flow meter and telemetry system integration with HMWSSB Central SCADA control center.
3. Capital contribution charges Rs. 1,42,50,000/- received vide Challan No. TS-HMWSSB-2025-08129.

Chief General Manager (Engineering), HMWSSB
"""
    }

    for filename, content in sample_files.items():
        file_path = os.path.join(UPLOADS_DIR, filename)
        if not os.path.exists(file_path):
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)

def seed_database():
    """Populates database with realistic initial Indian real estate data."""
    init_db()
    create_sample_document_files()

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Clear existing data to allow clean re-seeding
    cursor.execute("DELETE FROM verified_deadlines")
    cursor.execute("DELETE FROM notifications")
    cursor.execute("DELETE FROM activity_logs")
    cursor.execute("DELETE FROM documents")
    cursor.execute("DELETE FROM approvals")
    cursor.execute("DELETE FROM authorities")
    cursor.execute("DELETE FROM projects")
    cursor.execute("DELETE FROM users")

    # 1. Users
    users_data = [
        (1, 'Vikramaditya Sharma', 'vikram.sharma@prideinfra.com', 'Admin', 'Legal & Regulatory Compliance', 'VS', '+91 98490 12345'),
        (2, 'Pooja Nambiar', 'pooja.nambiar@prideinfra.com', 'Legal Manager', 'Municipal & Statutory Sanctions', 'PN', '+91 97011 23456'),
        (3, 'Kiran Kumar Reddy', 'kiran.reddy@prideinfra.com', 'Legal Executive', 'Statutory Approvals & Liaison', 'KR', '+91 96180 34567'),
        (4, 'Sneha Ananth', 'sneha.ananth@prideinfra.com', 'Legal Executive', 'RERA & Environmental Compliance', 'SA', '+91 98481 45678'),
        (5, 'Sanjay Singhania', 'sanjay.singhania@prideinfra.com', 'Management', 'Executive Leadership / MD Office', 'SS', '+91 98200 56789')
    ]
    cursor.executemany("""
    INSERT INTO users (id, name, email, role, department, avatar, phone)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """, users_data)

    # 2. Authorities
    authorities_data = [
        (1, 'HMDA', 'Hyderabad Metropolitan Development Authority', 'HMDA',
         'Nodal authority for master plan zoning, layout approvals, and multi-storeyed building technical sanctions across 7,257 sq.km MMR.',
         'Hyderabad Metropolitan Region', 'TS-bPASS / HMDA Citizen Portal', 'planning@hmda.gov.in', '040-27003311', 'Swarna Jayanti Complex, Sanjeeva Reddy Nagar, Hyderabad'),
        
        (2, 'GHMC', 'Greater Hyderabad Municipal Corporation', 'GHMC',
         'Municipal sanction authority for building permits, plinth level inspections, setback verifications, and Occupancy Certificates (OC).',
         'Greater Hyderabad Core Area', 'TS-bPASS Municipal Desk', 'chiefplanner@ghmc.gov.in', '040-21111111', 'Head Office, Tank Bund Road, Hyderabad - 500063'),
        
        (3, 'TG_RERA', 'Telangana Real Estate Regulatory Authority', 'Telangana RERA',
         'Statutory regulatory body under RERA Act 2016 for project registrations, escrow compliance, QPR filings, and allottee dispute adherence.',
         'State of Telangana', 'TSRERA Online Portal', 'secretary-rera@telangana.gov.in', '040-27632424', 'RTC Cross Roads, Chikkadpally, Hyderabad - 500020'),
        
        (4, 'FIRE', 'Telangana State Disaster Response and Fire Services Dept', 'Fire Services',
         'State statutory fire safety authority issuing Provisional Fire NOC (pre-construction) and Final Fire NOC (post-construction/occupancy).',
         'State of Telangana', 'TS Fire NOC Management System', 'dg.fire@telangana.gov.in', '040-23442944', 'State Fire Headquarters, Mint Compound, Hyderabad'),
        
        (5, 'AAI', 'Airports Authority of India (NOCAS)', 'AAI',
         'Civil aviation authority issuing height clearance NOC for structures within obstacle limitation surfaces of Rajiv Gandhi Intl Airport (RGIA) & Begumpet Airport.',
         'Hyderabad Airport Funnel Zone', 'AAI NOCAS v2.0 System', 'nocas.hyd@aai.aero', '040-24008123', 'Rajiv Gandhi International Airport, Shamshabad, Hyderabad'),
        
        (6, 'TSPCB', 'Telangana State Pollution Control Board', 'TSPCB',
         'Environmental authority enforcing Water & Air Acts: Consent for Establishment (CFE), Environmental Clearance (SEIAA), and Consent for Operation (CFO).',
         'State of Telangana', 'TS-OCMMS Environment Portal', 'membersecy@tspcb.gov.in', '040-23887500', 'Paryavaran Bhavan, A-3, Sanathnagar, Hyderabad - 500018'),
        
        (7, 'HMWSSB', 'Hyderabad Metropolitan Water Supply & Sewerage Board', 'HMWSSB',
         'Water authority providing technical feasibility, water volume quotas, sewer drainage connectivity NOCs, and pipeline infrastructure integration.',
         'Hyderabad Metropolitan Area', 'HMWSSB Commercial Single Window', 'cgme@hmwssb.in', '040-23442844', 'HMWSSB Head Office, Khairatabad, Hyderabad - 500004'),
        
        (8, 'TSSPDCL', 'Telangana State Southern Power Distribution Co Ltd', 'TSSPDCL',
         'Electricity distribution company providing High Tension (HT) power infrastructure feasibility, dedicated transformer sanction, and substation NOC.',
         'Southern Telangana Grid', 'TSSPDCL HT Consumer Portal', 'se.commercial@tssspdcl.in', '040-23431100', 'Vidyut Soudha, Somajiguda, Hyderabad - 500082'),
        
        (9, 'REVENUE', 'Revenue Department & District Collectorate', 'Revenue / Collectorate',
         'Land revenue authorities handling title clearance verification, encumbrance certification, NALA (Non-Agricultural Land Assessment) conversion orders.',
         'Ranga Reddy & Medchal Districts', 'Dharani Integrated Land Portal', 'collector-rr@telangana.gov.in', '040-23237380', 'District Collectorate Complex, Lakdikapul, Hyderabad')
    ]
    cursor.executemany("""
    INSERT INTO authorities (id, code, name, short_name, description, jurisdiction, portal_name, contact_email, contact_phone, address)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, authorities_data)

    # 3. Projects
    projects_data = [
        (1, 'PRJ-HYD-001', 'Pride Skyview Residences', 'Financial District, Gachibowli, Hyderabad',
         'Rajesh Kulkarni', '2024-03-01', '2028-12-31', 'Under Construction', 'P02400005821',
         'Residential High-Rise', '1.85 Million Sq.Ft',
         'Ultra-luxury high-rise residential development consisting of 4 towers with G+35 floors, clubhouse, sports arena, and 4-tier basement car parking.'),
        
        (2, 'PRJ-HYD-002', 'Horizon Cyber Park SEZ', 'HITEC City, Madhapur, Hyderabad',
         'Sunita Deshmukh', '2023-08-15', '2027-06-30', 'Under Construction', 'P02400006190',
         'Commercial Tech Park', '2.80 Million Sq.Ft',
         'State-of-the-art LEED Platinum commercial IT/ITES SEZ tech park with twin 22-storey towers, high-density fiber, and integrated retail hub.'),
        
        (3, 'PRJ-HYD-003', 'Emerald Meadows Luxury Villas', 'Tellapur, Sanga Reddy District, Hyderabad',
         'Vikramaditya Rao', '2024-01-10', '2027-03-31', 'Statutory Clearance', 'P02400004902',
         'Luxury Villa Community', '0.75 Million Sq.Ft',
         'Exclusive gated villa sanctuary spanning 32 acres with 180 triplex bespoke villas, Central Lake promenade, private club, and rainwater harvesting.'),
        
        (4, 'PRJ-HYD-004', 'Lakefront Business Gateway & Mall', 'Khajaguda - Nanakramguda Junction, Hyderabad',
         'Anita Cherian', '2024-09-01', '2029-04-30', 'Planning', 'Pending Application',
         'Mixed-Use Retail & Corporate', '1.40 Million Sq.Ft',
         'Flagship mixed-use lifestyle destination featuring high-street shopping mall, multiplex, fine-dining promenade, and G+18 corporate office tower.'),
        
        (5, 'PRJ-HYD-005', 'Serene Valley Integrated Township', 'Kompally, Medchal-Malkajgiri District, Hyderabad',
         'Ramesh Varma', '2023-02-01', '2028-09-30', 'Finishing Stage', 'P02400008244',
         'Integrated Township', '3.20 Million Sq.Ft',
         '45-acre master-planned integrated township offering mid-income residential apartments (12 towers, G+14), community school, healthcare center, and commercial zone.')
    ]
    cursor.executemany("""
    INSERT INTO projects (id, code, name, location, project_manager, start_date, estimated_completion, status, rera_number, project_type, total_builtup_area, description)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, projects_data)

    # 4. Statutory Approvals
    # Dates relative to current date (2026-11-18)
    # Statuses: 'Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required', 'Approved', 'Rejected', 'Expired'
    approvals_data = [
        # PRJ 1: Pride Skyview Residences
        (1, 'LGL-2026-001', 1, 4, 'Provisional Fire NOC (G+35 High-Rise)', 'Fire Services',
         'TS-FIRE-2025-NOC-8912', '2025-06-15', 'Clarification Required', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-05', '2026-11-25', '2030-06-14', 1, '2030-03-15', 'Critical',
         'Authority issued Shortfall Query Notice on 10-Nov-2026 regarding 12m perimeter driveway clearance at Tower-2 and staircase pressurization fans. Reply drafted and awaiting technical sign-off.',
         'Pending Review', 2, 'Pooja Nambiar', 'Architectural revision of driveway layout verified. Ready for upload after CFO signoff.', 75000.0, 'CHL-FIRE-8912-A'),
        
        (2, 'LGL-2026-002', 1, 5, 'AAI Height Clearance NOC (NOCAS)', 'AAI',
         'AAI/NOC/2025/HYD/092', '2024-11-04', 'Approved', 4, 'Sneha Ananth', 'Vikramaditya Sharma',
         '2025-02-15', '2025-03-31', '2033-02-28', 1, '2032-11-30', 'High',
         'Height clearance NOC accorded for maximum top elevation 685.50m AMSL (145.8m AGL) covering all 4 towers and overhead structures.',
         'Review Approved', 2, 'Pooja Nambiar', 'Clearance order archived in repository.', 125000.0, 'CHL-AAI-092-B'),
        
        (3, 'LGL-2026-003', 1, 3, 'Telangana RERA Project Registration', 'Telangana RERA',
         'P02400005821', '2025-01-10', 'Approved', 4, 'Sneha Ananth', 'Vikramaditya Sharma',
         '2025-03-01', '2025-04-15', '2029-12-31', 1, '2029-09-30', 'High',
         'Project registration certificate issued. 70% Escrow Account linked with HDFC Bank Gachibowli branch. QPR filings up-to-date.',
         'Review Approved', 2, 'Pooja Nambiar', 'Certificate received and handed over to marketing compliance.', 250000.0, 'CHL-RERA-5821'),
        
        (4, 'LGL-2026-004', 1, 2, 'GHMC Plinth Level Inspection Sanction', 'GHMC',
         'GHMC/MSB/PLN/2026/104', '2026-10-14', 'Under Review', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-10', '2026-12-20', '2027-12-10', 0, None, 'Medium',
         'Site inspection conducted by GHMC Town Planning Section Officers on 05-Nov-2026. Setback measurements submitted, awaiting final signoff.',
         'None', None, None, None, 45000.0, 'CHL-GHMC-104'),
        
        (5, 'LGL-2026-005', 1, 1, 'HMDA Technical Sanction & Master Plan Feasibility', 'HMDA',
         'HMDA/DEV/PLG/2025/0892', '2024-09-20', 'Approved', 2, 'Pooja Nambiar', 'Vikramaditya Sharma',
         '2025-01-15', '2025-01-31', '2029-01-14', 1, '2028-10-15', 'High',
         'Full technical sanction accorded for 4 Towers G+35 floors with Premium FSI 4.25 sanctioned under TS-bPASS.',
         'Review Approved', 1, 'Vikramaditya Sharma', 'Sanction order active and in compliance.', 480000.0, 'CHL-HMDA-0892'),

        # PRJ 2: Horizon Cyber Park SEZ
        (6, 'LGL-2026-006', 2, 6, 'TSPCB Consent for Operation (CFO) Tower-B', 'TSPCB',
         'TSPCB/CFO/RO-HYD/2026/410', '2026-10-25', 'Ready for Submission', 4, 'Sneha Ananth', 'Pooja Nambiar',
         '2027-01-15', '2026-11-30', '2031-12-31', 1, '2031-09-30', 'Critical',
         'All laboratory testing reports for 300 KLD MBBR STP effluent and DG stack emission acoustics compiled. Final inspection scheduled.',
         'Review Approved', 2, 'Pooja Nambiar', 'Documentation verified. Legal executive approved for TS-OCMMS submission.', 180000.0, 'CHL-TSPCB-410'),
        
        (7, 'LGL-2026-007', 2, 7, 'HMWSSB Water Feasibility & Pipeline Connection NOC', 'HMWSSB',
         'HMWSSB/CGM(E)/D-VI/FEAS-7819', '2025-04-12', 'Approved', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2025-06-20', '2025-07-15', '2030-06-19', 1, '2030-03-19', 'Medium',
         'Sanctioned water quota of 450 KLD from Krishna Water Phase-III Trunk line. Flow meter and SCADA telemetry installed.',
         'Review Approved', 2, 'Pooja Nambiar', 'Agreement executed.', 1425000.0, 'CHL-HMWSSB-7819'),
        
        (8, 'LGL-2026-008', 2, 8, 'TSSPDCL Dedicated 33/11 KV Substation Sanction', 'TSSPDCL',
         'TSSPDCL/SE/COMM/2026/092', '2026-08-10', 'Submitted', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-15', '2026-11-20', '2028-08-10', 0, None, 'Critical',
         'Official statutory deadline 20-Nov-2026 approaching! Application submitted for 12.5 MVA dedicated dual-feeder power connection. Superintending Engineer meeting scheduled.',
         'None', None, None, None, 950000.0, 'CHL-TSSPDCL-092'),
        
        (9, 'LGL-2026-009', 2, 2, 'GHMC Occupancy Certificate (OC) Tower-A', 'GHMC',
         'GHMC/OC/TP/2026/782', '2026-09-05', 'Clarification Required', 2, 'Pooja Nambiar', 'Vikramaditya Sharma',
         '2026-11-28', '2026-11-15', '2036-11-15', 0, None, 'Critical',
         'OVERDUE! Official deadline passed on 15-Nov-2026. Municipal Town Planning team raised query regarding vehicular parking mechanical stack clearance certificate.',
         'Pending Review', 1, 'Vikramaditya Sharma', 'Parking consultant test certificate required immediately.', 320000.0, 'CHL-GHMC-OC-782'),

        # PRJ 3: Emerald Meadows Luxury Villas
        (10, 'LGL-2026-010', 3, 6, 'TSPCB Consent for Establishment (CFE)', 'TSPCB',
         'TSPCB/CFE/RO-RCP/2025-1109', '2024-10-18', 'Approved', 4, 'Sneha Ananth', 'Vikramaditya Sharma',
         '2025-01-22', '2025-02-15', '2030-01-21', 1, '2029-10-21', 'High',
         'CFE issued for 180 triplex residential villas with 150 KLD MBBR STP and organic waste composting facility.',
         'Review Approved', 2, 'Pooja Nambiar', 'CFE compliance condition checklist drafted.', 210000.0, 'CHL-TSPCB-1109'),
        
        (11, 'LGL-2026-011', 3, 9, 'Revenue Dept NALA Land Conversion Order (32 Acres)', 'Revenue / Collectorate',
         'REV-NALA-RR-2024-3491', '2024-04-10', 'Approved', 3, 'Kiran Kumar Reddy', 'Vikramaditya Sharma',
         '2024-07-28', '2024-08-30', '2099-12-31', 0, None, 'High',
         'District Collectorate issued statutory NALA agricultural to non-agricultural conversion proceedings after full land cess payment.',
         'Review Approved', 1, 'Vikramaditya Sharma', 'Land title conversion cleared and recorded in Dharani.', 1640000.0, 'CHL-NALA-3491'),
        
        (12, 'LGL-2026-012', 3, 1, 'HMDA Gated Community Layout & Master Plan Sanction', 'HMDA',
         'HMDA/LAYOUT/2025/3912', '2025-02-14', 'Approved', 2, 'Pooja Nambiar', 'Vikramaditya Sharma',
         '2025-06-18', '2025-07-01', '2030-06-17', 1, '2030-03-17', 'High',
         'Layout sanction order released with 10% open space mortgage release deed registered in favour of Metropolitan Commissioner.',
         'Review Approved', 1, 'Vikramaditya Sharma', 'Registered mortgage deed on file.', 840000.0, 'CHL-HMDA-3912'),
        
        (13, 'LGL-2026-013', 3, 3, 'Telangana RERA Quarterly Compliance (QPR-Q3)', 'Telangana RERA',
         'RERA/QPR/P02400004902/2026-Q3', '2026-10-05', 'Under Review', 4, 'Sneha Ananth', 'Pooja Nambiar',
         '2026-11-26', '2026-11-22', '2027-01-15', 0, None, 'High',
         'Architectural progress certificate (Form 1) and Engineer progress certificate (Form 2) uploaded. CA certificate (Form 3) under verification by RERA scrutiny cell.',
         'None', None, None, None, 15000.0, 'CHL-RERA-QPR3'),

        # PRJ 4: Lakefront Business Gateway & Mall
        (14, 'LGL-2026-014', 4, 8, 'TSSPDCL HT Power Infrastructure Feasibility', 'TSSPDCL',
         'TSSPDCL-FEAS-2026-551', '2026-11-02', 'Documents Pending', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-28', '2026-12-15', '2028-12-28', 0, None, 'Medium',
         'Load requirement calculations submitted (8.5 MVA). Pending single-line diagram (SLD) signed by chartered electrical engineer.',
         'Changes Requested', 2, 'Pooja Nambiar', 'Electrical consultants to provide SLD revision.', 25000.0, 'CHL-TSS-551'),
        
        (15, 'LGL-2026-015', 4, 1, 'HMDA Commercial Zoning & Master Plan Feasibility', 'HMDA',
         'HMDA-COMM-ZON-2026-189', '2026-09-12', 'Submitted', 2, 'Pooja Nambiar', 'Vikramaditya Sharma',
         '2026-12-18', '2026-12-05', '2028-12-18', 0, None, 'High',
         'Application filed for change of land use and commercial zoning clearance along Outer Ring Road Growth Corridor (ORR-GC).',
         'None', None, None, None, 350000.0, 'CHL-HMDA-189'),
        
        (16, 'LGL-2026-016', 4, 4, 'Provisional Fire NOC (Commercial Mall & Multiplex)', 'Fire Services',
         'TS-FIRE-COM-2026-4412', '2026-07-20', 'Rejected', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-10-15', '2026-09-30', '2027-09-30', 0, None, 'Critical',
         'Application returned with rejection remarks citing insufficiency of egress staircases in multiplex auditorium zone (screen 4 & 5). Revised MEP drawings being prepared for re-submission.',
         'Changes Requested', 2, 'Pooja Nambiar', 'Joint meeting held with chief fire consultant. Re-filing under progress.', 110000.0, 'CHL-FIRE-REJ'),
        
        (17, 'LGL-2026-017', 4, 3, 'Telangana RERA Project Registration Filing', 'Telangana RERA',
         'RERA-APPL-2026-9021', None, 'Draft', 4, 'Sneha Ananth', 'Pooja Nambiar',
         '2027-01-30', '2027-02-15', '2030-12-31', 1, '2030-09-30', 'High',
         'Drafting RERA prospectus and title search affidavit. Awaiting final HMDA sanction order before formal submission.',
         'None', None, None, None, 0.0, None),

        # PRJ 5: Serene Valley Integrated Township
        (18, 'LGL-2026-018', 5, 4, 'Provisional Fire NOC Renewal (Township Phase-1)', 'Fire Services',
         'TS-FIRE-2023-NOC-3109', '2023-08-10', 'Expired', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2023-10-15', '2023-11-01', '2026-10-14', 1, '2026-09-15', 'Critical',
         'EXPIRED ON 14-OCT-2026! Three-year provisional Fire NOC period lapsed. Renewal application drafted and site inspection fee challan generated. Urgent follow-up required.',
         'Pending Review', 2, 'Pooja Nambiar', 'Expedited renewal application prioritized.', 90000.0, 'CHL-FIRE-EXP'),
        
        (19, 'LGL-2026-019', 5, 2, 'GHMC Final Occupancy Certificate (Towers 1 to 6)', 'GHMC',
         'GHMC/OC/TOWNSHIP/2026/012', '2026-10-01', 'Under Review', 2, 'Pooja Nambiar', 'Vikramaditya Sharma',
         '2026-12-01', '2026-11-28', '2036-12-01', 0, None, 'High',
         'Joint inspection by City Town Planning section and Executive Engineer completed on 08-Nov-2026. Handover clearance file sent to Municipal Commissioner for final signature.',
         'Review Approved', 1, 'Vikramaditya Sharma', 'Pending Commissioner sign-off.', 520000.0, 'CHL-GHMC-OC012'),
        
        (20, 'LGL-2026-020', 5, 6, 'TSPCB Environmental Clearance (EC) Extension Phase-2', 'TSPCB',
         'SEIAA/TS/EC-EXT/2026-88', '2026-08-18', 'Submitted', 4, 'Sneha Ananth', 'Pooja Nambiar',
         '2026-12-22', '2026-12-05', '2031-12-22', 1, '2031-09-22', 'Medium',
         'Application for 5-year extension of Environmental Clearance under EIA Notification 2006 submitted before State Expert Appraisal Committee (SEAC).',
         'None', None, None, None, 275000.0, 'CHL-EC-EXT88'),

        # Additional diverse records across projects
        (21, 'LGL-2026-021', 1, 8, 'TSSPDCL 11KV Construction Power Connection', 'TSSPDCL',
         'TSSPDCL-LT-2024-819', '2024-05-10', 'Approved', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2024-06-25', '2024-07-10', '2028-12-31', 0, None, 'Low',
         'Temporary construction supply energized with 250 KVA transformer yard.',
         'Review Approved', 2, 'Pooja Nambiar', 'Commissioning report archived.', 115000.0, 'CHL-TSS-PWR1'),
        
        (22, 'LGL-2026-022', 3, 4, 'Provisional Fire NOC (Clubhouse & Amenities G+2)', 'Fire Services',
         'TS-FIRE-VILLA-2025-771', '2025-05-18', 'Approved', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2025-07-12', '2025-08-01', '2030-07-11', 1, '2030-04-11', 'Medium',
         'Fire safety clearance accorded for 45,000 sq.ft clubhouse with external hydrant network and automatic hose reels.',
         'Review Approved', 2, 'Pooja Nambiar', 'NOC letter attached.', 45000.0, 'CHL-FIRE-CLUB'),
        
        (23, 'LGL-2026-023', 5, 1, 'HMDA Layout Compound Wall & Boundary Feasibility', 'HMDA',
         'HMDA-BOUND-2026-44', '2026-11-05', 'Documents Pending', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-30', '2027-01-15', '2028-12-30', 0, None, 'Low',
         'Boundary demarcation sketches from Mandal Revenue Inspector pending upload.',
         'None', None, None, None, 18000.0, 'CHL-HMDA-B44'),
        
        (24, 'LGL-2026-024', 2, 5, 'AAI Height Re-Validation for Rooftop Helipad', 'AAI',
         'AAI-HELI-HYD-2026-19', '2026-10-10', 'Under Review', 4, 'Sneha Ananth', 'Vikramaditya Sharma',
         '2026-12-18', '2026-11-28', '2034-10-10', 0, None, 'High',
         'Specialized aeronautical study report submitted for emergency medical rooftop helipad at Horizon Cyber Park Tower-A.',
         'Pending Review', 1, 'Vikramaditya Sharma', 'Aviation consultant review in progress.', 350000.0, 'CHL-AAI-HELI'),

        (25, 'LGL-2026-025', 1, 7, 'HMWSSB Permanent Sewage Discharge Connection Sanction', 'HMWSSB',
         'HMWSSB-SEW-2026-901', '2026-11-12', 'Ready for Submission', 3, 'Kiran Kumar Reddy', 'Pooja Nambiar',
         '2026-12-25', '2026-11-26', '2031-12-25', 1, '2031-09-25', 'Critical',
         'Official deadline 26-Nov-2026 (7 days remaining)! Complete hydraulic calculation and manhole tie-in drawings finalized.',
         'Review Approved', 2, 'Pooja Nambiar', 'Ready for formal physical submission at Khairatabad office.', 210000.0, 'CHL-SEW-901')
    ]
    cursor.executemany("""
    INSERT INTO approvals (
        id, approval_code, project_id, authority_id, approval_type, authority_name,
        reference_number, submission_date, current_status, assigned_to_id, assigned_to_name, assigned_by_name,
        expected_approval_date, official_deadline, validity_expiry_date, renewal_required, renewal_due_date, priority,
        remarks, internal_review_status, internal_reviewer_id, internal_reviewer_name, internal_review_comments, fee_amount, challan_number
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, approvals_data)

    # 5. Documents
    documents_data = [
        (1, 'DOC-2026-001', 'HMDA Technical Sanction Order & Approved Plans', 1, 5, 'HMDA',
         'Approval Letters', 'PDF', 'hmda_layout_sanction_PRJ001.pdf', '3.8 MB', 'v1.0',
         'Pooja Nambiar', '2025-01-16 10:30:00', 'Verified', 'Vikramaditya Sharma', '2025-01-18 14:00:00', 'Sanction conditions verified against Master Plan 2031.'),
        
        (2, 'DOC-2026-002', 'Provisional Fire NOC (G+35 High Rise) Order', 1, 1, 'Fire Services',
         'NOCs', 'PDF', 'fire_noc_provisional_PRJ001.pdf', '2.4 MB', 'v1.0',
         'Kiran Kumar Reddy', '2025-06-16 11:15:00', 'Verified', 'Pooja Nambiar', '2025-06-17 09:45:00', 'Provisional NOC verified. Fire driveway query noted.'),
        
        (3, 'DOC-2026-003', 'Telangana RERA Registration Certificate', 1, 3, 'Telangana RERA',
         'Registration Certificates', 'PDF', 'ts_rera_reg_certificate_PRJ001.pdf', '1.9 MB', 'v1.0',
         'Sneha Ananth', '2025-03-02 16:20:00', 'Verified', 'Vikramaditya Sharma', '2025-03-03 11:30:00', 'Escrow account verification confirmed with HDFC.'),
        
        (4, 'DOC-2026-004', 'AAI Height Clearance NOC Certificate (145.8m AGL)', 1, 2, 'AAI',
         'NOCs', 'PDF', 'aai_height_clearance_noc_PRJ001.pdf', '1.2 MB', 'v1.0',
         'Sneha Ananth', '2025-02-16 14:10:00', 'Verified', 'Pooja Nambiar', '2025-02-17 10:00:00', 'AMSL coordinates verified against Survey of India benchmark.'),
        
        (5, 'DOC-2026-005', 'TSPCB Consent for Establishment (CFE) Order', 3, 10, 'TSPCB',
         'Approval Letters', 'PDF', 'tspcb_cfe_order_PRJ003.pdf', '4.1 MB', 'v1.0',
         'Sneha Ananth', '2025-01-23 15:45:00', 'Verified', 'Pooja Nambiar', '2025-01-24 16:30:00', '150 KLD STP conditions accepted.'),
        
        (6, 'DOC-2026-006', 'HMWSSB Water Feasibility Sanction & Pipeline Tie-in', 2, 7, 'HMWSSB',
         'Approval Letters', 'PDF', 'hmwssb_water_sanction_PRJ002.pdf', '2.7 MB', 'v1.0',
         'Kiran Kumar Reddy', '2025-06-21 12:00:00', 'Verified', 'Pooja Nambiar', '2025-06-22 10:15:00', 'Capital contribution fee receipt attached.'),
        
        (7, 'DOC-2026-007', 'Revenue Dept NALA Land Conversion Proceedings', 3, 11, 'Revenue / Collectorate',
         'Supporting Documents', 'PDF', 'hmda_layout_sanction_PRJ001.pdf', '5.2 MB', 'v1.0',
         'Kiran Kumar Reddy', '2024-07-29 11:00:00', 'Verified', 'Vikramaditya Sharma', '2024-07-30 09:30:00', 'Collectorate order entered in Dharani portal.'),
        
        (8, 'DOC-2026-008', 'Fire Services Shortfall Clarification Response Draft', 1, 1, 'Fire Services',
         'Application Forms', 'PDF', 'fire_noc_provisional_PRJ001.pdf', '3.1 MB', 'v1.2',
         'Kiran Kumar Reddy', '2026-11-12 17:30:00', 'Pending', None, None, 'Revised 12m clear driveway drawings attached for review.'),
        
        (9, 'DOC-2026-009', 'GHMC Setback & Plinth Verification Survey Map', 1, 4, 'GHMC',
         'Building Plans', 'DWG', 'hmda_layout_sanction_PRJ001.pdf', '6.5 MB', 'v2.0',
         'Kiran Kumar Reddy', '2026-10-15 10:00:00', 'Pending', None, None, 'Licensed Surveyor signed plinth level drawing.'),
        
        (10, 'DOC-2026-010', 'TSPCB CFO Application Dossier & STP Test Reports', 2, 6, 'TSPCB',
         'Application Forms', 'PDF', 'tspcb_cfe_order_PRJ003.pdf', '8.4 MB', 'v1.0',
         'Sneha Ananth', '2026-10-26 14:30:00', 'Verified', 'Pooja Nambiar', '2026-10-27 11:00:00', 'NABL accredited lab reports included.'),
        
        (11, 'DOC-2026-011', 'TSSPDCL Dedicated Substation Single Line Diagram (SLD)', 2, 8, 'TSSPDCL',
         'Building Plans', 'PDF', 'hmwssb_water_sanction_PRJ002.pdf', '4.2 MB', 'v1.1',
         'Kiran Kumar Reddy', '2026-08-11 15:00:00', 'Verified', 'Pooja Nambiar', '2026-08-12 10:00:00', 'Chartered electrical engineer endorsed.'),
        
        (12, 'DOC-2026-012', 'GHMC Occupancy Certificate Parking Clearance Affidavit', 2, 9, 'GHMC',
         'Supporting Documents', 'PDF', 'hmda_layout_sanction_PRJ001.pdf', '1.8 MB', 'v1.0',
         'Pooja Nambiar', '2026-09-06 16:00:00', 'Pending', None, None, 'Under verification by GHMC Additional Commissioner.'),
        
        (13, 'DOC-2026-013', 'TSRERA QPR-Q3 Chartered Accountant Form-3 Certificate', 3, 13, 'Telangana RERA',
         'Supporting Documents', 'PDF', 'ts_rera_reg_certificate_PRJ001.pdf', '2.2 MB', 'v1.0',
         'Sneha Ananth', '2026-10-06 12:30:00', 'Verified', 'Pooja Nambiar', '2026-10-07 14:00:00', 'Escrow account withdrawals audit verified.'),
        
        (14, 'DOC-2026-014', 'Lakefront Mall Multiplex Architectural Exit Plan', 4, 16, 'Fire Services',
         'Building Plans', 'PDF', 'fire_noc_provisional_PRJ001.pdf', '7.1 MB', 'v2.1',
         'Kiran Kumar Reddy', '2026-10-20 11:20:00', 'Pending', None, None, 'Re-designed emergency evacuation stairways following initial rejection.'),
        
        (15, 'DOC-2026-015', 'Serene Valley Phase-1 Expired Fire NOC Renewal Application', 5, 18, 'Fire Services',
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
         'Uploaded document: Fire Services Shortfall Clarification Response Draft (v1.2).', None, 'DOC-2026-008', '2026-11-12 17:30:00'),
        
        (4, 9, 2, 'Vikramaditya Sharma', 'Admin', 'DEADLINE_UPDATED',
         'Marked official deadline as OVERDUE. Instructed Legal Manager Pooja Nambiar to take urgent hearing with GHMC Commissioner.', '2026-11-15', 'OVERDUE', '2026-11-16 09:30:00'),
        
        (5, 6, 2, 'Pooja Nambiar', 'Legal Manager', 'STATUS_CHANGE',
         'Status moved to "Ready for Submission" after verifying comprehensive STP lab tests and acoustic enclosure reports.', 'Documents Pending', 'Ready for Submission', '2026-11-14 15:10:00'),
        
        (6, 18, 5, 'Kiran Kumar Reddy', 'Legal Executive', 'STATUS_CHANGE',
         'Flagged approval record as EXPIRED. Provisional Fire NOC passed 3-year term on 14-Oct-2026.', 'Approved', 'Expired', '2026-10-15 10:00:00'),
        
        (7, 25, 1, 'Kiran Kumar Reddy', 'Legal Executive', 'ASSIGNMENT',
         'Approval request assigned to Kiran Kumar Reddy by Pooja Nambiar with High priority deadline 26-Nov-2026.', 'Unassigned', 'Kiran Kumar Reddy', '2026-11-12 09:15:00'),
        
        (8, 8, 2, 'Pooja Nambiar', 'Legal Manager', 'DEADLINE_UPDATED',
         'Verified regulatory deadline 20-Nov-2026 entered based on TSSPDCL Consumer Charter 60-day statutory time limit.', '2026-11-30', '2026-11-20', '2026-11-13 14:00:00'),
        
        (9, 16, 4, 'Pooja Nambiar', 'Legal Manager', 'INTERNAL_REVIEW',
         'Internal technical review completed on revised multiplex egress stairs. Changes requested to increase door width from 1.5m to 2.0m.', 'Pending Review', 'Changes Requested', '2026-11-08 12:00:00'),
        
        (10, 3, 1, 'Vikramaditya Sharma', 'Admin', 'RECORD_CREATED',
         'Initial statutory approval record registered for Telangana RERA Project Registration under Section 5.', None, 'LGL-2026-003', '2025-01-10 10:00:00')
    ]
    cursor.executemany("""
    INSERT INTO activity_logs (id, approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, activity_data)

    # 7. Notifications
    notifications_data = [
        (1, 'URGENT: Fire NOC Shortfall Query Pending', 'Pride Skyview Residences: TS-FIRE-2025-NOC-8912 requires clarification reply by 25-Nov-2026 (7 days remaining).', 'URGENT', 1, 1, 0, '2026-11-18 09:00:00'),
        (2, 'OVERDUE: GHMC Occupancy Certificate Tower-A', 'Horizon Cyber Park: Official deadline passed on 15-Nov-2026. Follow-up required immediately with Town Planning.', 'URGENT', 9, 2, 0, '2026-11-18 08:30:00'),
        (3, 'UPCOMING DEADLINE: TSSPDCL Substation Sanction', 'Horizon Cyber Park: Statutory charter deadline on 20-Nov-2026 (2 days remaining).', 'WARNING', 8, 2, 0, '2026-11-18 08:00:00'),
        (4, 'CERTIFICATE EXPIRED: Fire NOC Phase-1', 'Serene Valley: Provisional Fire NOC expired on 14-Oct-2026. Renewal filing pending.', 'WARNING', 18, 5, 0, '2026-11-17 14:00:00'),
        (5, 'ACTION REQUIRED: HMWSSB Sewage Connection', 'Pride Skyview: Official submission deadline on 26-Nov-2026. File ready for physical dispatch.', 'INFO', 25, 1, 0, '2026-11-16 11:00:00'),
        (6, 'INTERNAL REVIEW COMPLETED: TSPCB CFO Tower-B', 'Horizon Cyber Park: Legal Manager Pooja Nambiar marked application Ready for Submission.', 'SUCCESS', 6, 2, 1, '2026-11-15 16:30:00')
    ]
    cursor.executemany("""
    INSERT INTO notifications (id, title, message, type, approval_id, project_id, is_read, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, notifications_data)

    # 8. Verified Deadlines (Section 6 Requirement)
    verified_deadlines_data = [
        (1, 1, 'Telangana Fire Services Act 1999, Section 13(2) & Rules - 15-Day Shortfall Cure Period', 'Pooja Nambiar', '2026-11-10', '2026-11-25', 'Statutory response notice issued by DG Fire Services granting 15 calendar days to furnish amended site drawings.'),
        (2, 8, 'Telangana Electricity Regulatory Commission (Distribution Code) 2014, Regulation 4.2 - 60-Day SLA', 'Kiran Kumar Reddy', '2026-08-10', '2026-11-20', 'Mandatory time limit for DISCOM to convey technical sanction on dedicated 33KV substation scheme.'),
        (3, 9, 'TS-bPASS Act 2020, Section 7 - Mandatory 21-Day Period for Occupancy Certificate Disposal', 'Pooja Nambiar', '2026-09-05', '2026-11-15', 'Statutory 21-day timeline from date of joint physical inspection for issuance of Occupancy Certificate.'),
        (4, 25, 'HMWSSB Act 1989 & Water Regulations, Form-IV Technical Sanction Period', 'Kiran Kumar Reddy', '2026-11-12', '2026-11-26', 'Official submission window for permanent sewer line connection before monsoon works embargo.')
    ]
    cursor.executemany("""
    INSERT INTO verified_deadlines (id, approval_id, statutory_act_reference, entered_by, entered_date, verified_deadline_date, regulatory_notes)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """, verified_deadlines_data)

    conn.commit()
    conn.close()
    print("Database successfully seeded with realistic Indian Real Estate statutory approval records!")

if __name__ == '__main__':
    seed_database()
