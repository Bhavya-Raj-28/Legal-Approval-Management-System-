"""
Database configuration and schema management for Legal Approval Management System.
Uses SQLite for robust local transactional persistence.
"""
import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), 'legal_approvals.db')

def get_db_connection():
    """Returns a SQLite connection with Row row_factory for dict-like access."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    """Initializes database schema if tables do not exist."""
    conn = get_db_connection()
    cursor = conn.cursor()

    # Users Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('Admin', 'Legal Manager', 'Legal Executive', 'Management')),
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

    conn.commit()
    conn.close()

if __name__ == '__main__':
    init_db()
    print("Database tables initialized successfully.")
