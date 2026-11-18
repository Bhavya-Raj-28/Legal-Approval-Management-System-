"""
Flask REST API and Application Server for Legal Approval Management System.
Provides endpoints for Dashboard Analytics, Project Management, Statutory Approvals,
ServiceNow-style Workflows, Document Repository, Deadlines & Renewals, and Reports.
"""
import os
import csv
import io
import json
import sqlite3
from datetime import datetime, date, timedelta
from werkzeug.utils import secure_filename
from flask import Flask, request, jsonify, render_template, send_from_directory, Response, send_file
from database import get_db_connection, init_db

app = Flask(__name__, static_folder='static', template_folder='templates')
app.config['SECRET_KEY'] = 'legal-mgmt-system-secret-key-2026'
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50 MB max limit

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Helper function to get current date string in ISO format
def today_str():
    # Application local date
    return "2026-11-18"

def row_to_dict(row):
    return dict(row) if row else None

def rows_to_list(rows):
    return [dict(r) for r in rows]

# ============================================================================
# 1. DASHBOARD & OVERVIEW APIS
# ============================================================================

@app.route('/api/stats', methods=['GET'])
def get_dashboard_stats():
    """Returns aggregated KPI metrics, status distributions, and attention lists."""
    conn = get_db_connection()
    cursor = conn.cursor()
    curr_date = today_str()

    # 1. Total counts
    total_projects = cursor.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
    total_approvals = cursor.execute("SELECT COUNT(*) FROM approvals").fetchone()[0]
    approved_count = cursor.execute("SELECT COUNT(*) FROM approvals WHERE current_status = 'Approved'").fetchone()[0]
    rejected_count = cursor.execute("SELECT COUNT(*) FROM approvals WHERE current_status = 'Rejected'").fetchone()[0]
    expired_count = cursor.execute("SELECT COUNT(*) FROM approvals WHERE current_status = 'Expired'").fetchone()[0]
    
    pending_statuses = ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required')
    pending_count = cursor.execute(f"SELECT COUNT(*) FROM approvals WHERE current_status IN ({','.join(['?']*len(pending_statuses))})", pending_statuses).fetchone()[0]

    # Overdue count: official_deadline < curr_date and status NOT IN ('Approved', 'Rejected', 'Expired')
    overdue_count = cursor.execute("""
        SELECT COUNT(*) FROM approvals 
        WHERE official_deadline IS NOT NULL 
          AND official_deadline < ? 
          AND current_status NOT IN ('Approved', 'Rejected', 'Expired')
    """, (curr_date,)).fetchone()[0]

    # Upcoming deadlines within next 30 days
    date_30d = (datetime.strptime(curr_date, "%Y-%m-%d") + timedelta(days=30)).strftime("%Y-%m-%d")
    upcoming_deadlines_count = cursor.execute("""
        SELECT COUNT(*) FROM approvals 
        WHERE official_deadline IS NOT NULL 
          AND official_deadline >= ? 
          AND official_deadline <= ? 
          AND current_status NOT IN ('Approved', 'Rejected', 'Expired')
    """, (curr_date, date_30d)).fetchone()[0]

    # Renewals due / expiring within 90 days
    date_90d = (datetime.strptime(curr_date, "%Y-%m-%d") + timedelta(days=90)).strftime("%Y-%m-%d")
    renewals_due_count = cursor.execute("""
        SELECT COUNT(*) FROM approvals 
        WHERE renewal_required = 1 
          AND (validity_expiry_date <= ? OR renewal_due_date <= ? OR current_status = 'Expired')
    """, (date_90d, date_90d)).fetchone()[0]

    # 2. Status distribution
    all_statuses = [
        'Draft', 'Documents Pending', 'Ready for Submission', 'Submitted',
        'Under Review', 'Clarification Required', 'Approved', 'Rejected', 'Expired'
    ]
    status_counts = {}
    for st in all_statuses:
        cnt = cursor.execute("SELECT COUNT(*) FROM approvals WHERE current_status = ?", (st,)).fetchone()[0]
        status_counts[st] = cnt

    # 3. Project-wise approval statistics
    projects_stats_rows = cursor.execute("""
        SELECT 
            p.id, p.code, p.name, p.status as project_status, p.project_manager,
            COUNT(a.id) as total_approvals,
            SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved_count,
            SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending_count,
            SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected_count,
            SUM(CASE WHEN a.current_status = 'Expired' THEN 1 ELSE 0 END) as expired_count,
            SUM(CASE WHEN a.official_deadline < ? AND a.current_status NOT IN ('Approved', 'Rejected', 'Expired') THEN 1 ELSE 0 END) as overdue_count
        FROM projects p
        LEFT JOIN approvals a ON p.id = a.project_id
        GROUP BY p.id
        ORDER BY p.id ASC
    """, (curr_date,)).fetchall()
    
    project_stats = []
    for r in projects_stats_rows:
        d = dict(r)
        tot = d['total_approvals'] or 0
        appr = d['approved_count'] or 0
        d['completion_rate'] = round((appr / tot * 100), 1) if tot > 0 else 0
        project_stats.append(d)

    # 4. Authority-wise approval statistics
    auth_stats_rows = cursor.execute("""
        SELECT 
            auth.id, auth.code, auth.short_name, auth.name,
            COUNT(a.id) as total_approvals,
            SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved_count,
            SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending_count,
            SUM(CASE WHEN a.current_status = 'Clarification Required' THEN 1 ELSE 0 END) as clarification_count,
            SUM(CASE WHEN a.official_deadline < ? AND a.current_status NOT IN ('Approved', 'Rejected', 'Expired') THEN 1 ELSE 0 END) as overdue_count
        FROM authorities auth
        LEFT JOIN approvals a ON auth.id = a.authority_id
        GROUP BY auth.id
        ORDER BY total_approvals DESC
    """, (curr_date,)).fetchall()
    authority_stats = rows_to_list(auth_stats_rows)

    # 5. Approvals requiring immediate attention
    immediate_attention_rows = cursor.execute("""
        SELECT 
            a.*, p.name as project_name, p.code as project_code, auth.short_name as authority_short_name
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE 
            a.current_status = 'Clarification Required'
            OR (a.official_deadline IS NOT NULL AND a.official_deadline < ? AND a.current_status NOT IN ('Approved', 'Rejected', 'Expired'))
            OR (a.official_deadline IS NOT NULL AND a.official_deadline >= ? AND a.official_deadline <= ? AND a.current_status NOT IN ('Approved', 'Rejected', 'Expired'))
            OR (a.current_status = 'Expired')
        ORDER BY 
            CASE 
                WHEN a.official_deadline < ? AND a.current_status NOT IN ('Approved', 'Rejected', 'Expired') THEN 1
                WHEN a.current_status = 'Clarification Required' THEN 2
                WHEN a.current_status = 'Expired' THEN 3
                ELSE 4
            END,
            a.official_deadline ASC
        LIMIT 10
    """, (curr_date, curr_date, (datetime.strptime(curr_date, "%Y-%m-%d") + timedelta(days=7)).strftime("%Y-%m-%d"), curr_date)).fetchall()
    
    immediate_attention = []
    for r in immediate_attention_rows:
        item = dict(r)
        # Compute urgency label
        if item.get('official_deadline') and item['official_deadline'] < curr_date and item['current_status'] not in ('Approved', 'Rejected', 'Expired'):
            days_over = (datetime.strptime(curr_date, "%Y-%m-%d") - datetime.strptime(item['official_deadline'], "%Y-%m-%d")).days
            item['attention_reason'] = f'Overdue by {days_over} day(s)'
            item['urgency_badge'] = 'danger'
        elif item['current_status'] == 'Clarification Required':
            item['attention_reason'] = 'Authority Clarification Notice Pending'
            item['urgency_badge'] = 'warning'
        elif item['current_status'] == 'Expired':
            item['attention_reason'] = 'Statutory Validity Expired - Renewal Needed'
            item['urgency_badge'] = 'secondary'
        else:
            days_left = (datetime.strptime(item['official_deadline'], "%Y-%m-%d") - datetime.strptime(curr_date, "%Y-%m-%d")).days
            item['attention_reason'] = f'Official Deadline in {days_left} day(s)'
            item['urgency_badge'] = 'urgent'
        immediate_attention.append(item)

    # 6. Recent approval activity
    recent_activities = cursor.execute("""
        SELECT act.*, p.name as project_name, a.approval_code, a.approval_type
        FROM activity_logs act
        LEFT JOIN projects p ON act.project_id = p.id
        LEFT JOIN approvals a ON act.approval_id = a.id
        ORDER BY act.created_at DESC
        LIMIT 10
    """).fetchall()

    conn.close()

    return jsonify({
        'kpis': {
            'total_projects': total_projects,
            'total_approvals': total_approvals,
            'pending_approvals': pending_count,
            'approved_approvals': approved_count,
            'rejected_approvals': rejected_count,
            'overdue_approvals': overdue_count,
            'upcoming_deadlines': upcoming_deadlines_count,
            'renewals_due': renewals_due_count
        },
        'status_distribution': status_counts,
        'project_stats': project_stats,
        'authority_stats': authority_stats,
        'immediate_attention': immediate_attention,
        'recent_activities': rows_to_list(recent_activities),
        'as_of_date': curr_date
    })

# ============================================================================
# 2. PROJECT MANAGEMENT APIS
# ============================================================================

@app.route('/api/projects', methods=['GET', 'POST'])
def manage_projects():
    conn = get_db_connection()
    cursor = conn.cursor()
    curr_date = today_str()

    if request.method == 'GET':
        search = request.args.get('search', '').strip()
        status_filter = request.args.get('status', '').strip()

        query = """
            SELECT 
                p.*,
                COUNT(a.id) as total_approvals,
                SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved_count,
                SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending_count,
                SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected_count,
                SUM(CASE WHEN a.current_status = 'Expired' THEN 1 ELSE 0 END) as expired_count,
                SUM(CASE WHEN a.official_deadline < ? AND a.current_status NOT IN ('Approved', 'Rejected', 'Expired') THEN 1 ELSE 0 END) as overdue_count
            FROM projects p
            LEFT JOIN approvals a ON p.id = a.project_id
            WHERE 1=1
        """
        params = [curr_date]

        if search:
            query += " AND (p.name LIKE ? OR p.code LIKE ? OR p.location LIKE ? OR p.project_manager LIKE ? OR p.rera_number LIKE ?)"
            s = f"%{search}%"
            params.extend([s, s, s, s, s])

        if status_filter:
            query += " AND p.status = ?"
            params.append(status_filter)

        query += " GROUP BY p.id ORDER BY p.id ASC"

        rows = cursor.execute(query, params).fetchall()
        projects = []
        for r in rows:
            d = dict(r)
            tot = d['total_approvals'] or 0
            appr = d['approved_count'] or 0
            d['completion_rate'] = round((appr / tot * 100), 1) if tot > 0 else 0
            projects.append(d)

        conn.close()
        return jsonify(projects)

    elif request.method == 'POST':
        data = request.json or {}
        required = ['name', 'location', 'code', 'project_manager', 'start_date', 'status']
        for req in required:
            if not data.get(req):
                conn.close()
                return jsonify({'error': f"Field '{req}' is required"}), 400

        try:
            cursor.execute("""
                INSERT INTO projects (code, name, location, project_manager, start_date, estimated_completion, status, rera_number, project_type, total_builtup_area, description)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data['code'].strip(),
                data['name'].strip(),
                data['location'].strip(),
                data['project_manager'].strip(),
                data['start_date'],
                data.get('estimated_completion'),
                data['status'],
                data.get('rera_number', ''),
                data.get('project_type', 'Residential High-Rise'),
                data.get('total_builtup_area', ''),
                data.get('description', '')
            ))
            new_id = cursor.lastrowid

            # Add activity log
            user_name = data.get('created_by_user', 'System Administrator')
            user_role = data.get('created_by_role', 'Admin')
            cursor.execute("""
                INSERT INTO activity_logs (project_id, user_name, user_role, action_type, details, new_value)
                VALUES (?, ?, ?, 'RECORD_CREATED', ?, ?)
            """, (new_id, user_name, user_role, f"New project '{data['name']}' created with code {data['code']}", data['code']))

            conn.commit()
            conn.close()
            return jsonify({'success': True, 'id': new_id, 'message': 'Project created successfully'}), 201

        except sqlite3.IntegrityError as e:
            conn.close()
            return jsonify({'error': f'Project code must be unique. Error: {str(e)}'}), 400


@app.route('/api/projects/<int:project_id>', methods=['GET', 'PUT', 'DELETE'])
def project_details(project_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    project = cursor.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not project:
        conn.close()
        return jsonify({'error': 'Project not found'}), 404

    if request.method == 'GET':
        # Get all associated statutory approvals
        approvals = cursor.execute("""
            SELECT a.*, auth.name as authority_full_name, auth.short_name as authority_short_name, auth.portal_name
            FROM approvals a
            JOIN authorities auth ON a.authority_id = auth.id
            WHERE a.project_id = ?
            ORDER BY a.id ASC
        """, (project_id,)).fetchall()

        # Get all associated documents
        documents = cursor.execute("""
            SELECT d.*, a.approval_type, a.approval_code
            FROM documents d
            LEFT JOIN approvals a ON d.approval_id = a.id
            WHERE d.project_id = ?
            ORDER BY d.upload_date DESC
        """, (project_id,)).fetchall()

        # Get project activity history
        activities = cursor.execute("""
            SELECT act.*, a.approval_code, a.approval_type
            FROM activity_logs act
            LEFT JOIN approvals a ON act.approval_id = a.id
            WHERE act.project_id = ?
            ORDER BY act.created_at DESC
        """, (project_id,)).fetchall()

        # Compute summary
        tot = len(approvals)
        appr = sum(1 for a in approvals if a['current_status'] == 'Approved')
        comp_rate = round((appr / tot * 100), 1) if tot > 0 else 0

        project_dict = dict(project)
        project_dict['total_approvals'] = tot
        project_dict['approved_count'] = appr
        project_dict['completion_rate'] = comp_rate
        project_dict['approvals'] = rows_to_list(approvals)
        project_dict['documents'] = rows_to_list(documents)
        project_dict['activities'] = rows_to_list(activities)

        conn.close()
        return jsonify(project_dict)

    elif request.method == 'PUT':
        data = request.json or {}
        cursor.execute("""
            UPDATE projects SET
                name = COALESCE(?, name),
                location = COALESCE(?, location),
                project_manager = COALESCE(?, project_manager),
                start_date = COALESCE(?, start_date),
                estimated_completion = COALESCE(?, estimated_completion),
                status = COALESCE(?, status),
                rera_number = COALESCE(?, rera_number),
                project_type = COALESCE(?, project_type),
                total_builtup_area = COALESCE(?, total_builtup_area),
                description = COALESCE(?, description),
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (
            data.get('name'),
            data.get('location'),
            data.get('project_manager'),
            data.get('start_date'),
            data.get('estimated_completion'),
            data.get('status'),
            data.get('rera_number'),
            data.get('project_type'),
            data.get('total_builtup_area'),
            data.get('description'),
            project_id
        ))

        user_name = data.get('updated_by_user', 'System User')
        user_role = data.get('updated_by_role', 'Legal Manager')
        cursor.execute("""
            INSERT INTO activity_logs (project_id, user_name, user_role, action_type, details)
            VALUES (?, ?, ?, 'RECORD_UPDATED', ?)
        """, (project_id, user_name, user_role, f"Project '{project['name']}' profile updated."))

        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Project updated successfully'})

    elif request.method == 'DELETE':
        cursor.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Project deleted successfully'})

# ============================================================================
# 3. STATUTORY APPROVAL MANAGEMENT APIS
# ============================================================================

@app.route('/api/approvals', methods=['GET', 'POST'])
def manage_approvals():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'GET':
        project_id = request.args.get('project_id')
        authority_id = request.args.get('authority_id')
        status = request.args.get('status')
        assigned_to_id = request.args.get('assigned_to_id')
        priority = request.args.get('priority')
        search = request.args.get('search', '').strip()

        query = """
            SELECT 
                a.*,
                p.name as project_name, p.code as project_code, p.location as project_location,
                auth.short_name as authority_short_name, auth.code as authority_code, auth.portal_name
            FROM approvals a
            JOIN projects p ON a.project_id = p.id
            JOIN authorities auth ON a.authority_id = auth.id
            WHERE 1=1
        """
        params = []

        if project_id:
            query += " AND a.project_id = ?"
            params.append(project_id)
        if authority_id:
            query += " AND a.authority_id = ?"
            params.append(authority_id)
        if status:
            query += " AND a.current_status = ?"
            params.append(status)
        if assigned_to_id:
            query += " AND a.assigned_to_id = ?"
            params.append(assigned_to_id)
        if priority:
            query += " AND a.priority = ?"
            params.append(priority)
        if search:
            query += """ AND (
                a.approval_code LIKE ? OR 
                a.reference_number LIKE ? OR 
                a.approval_type LIKE ? OR 
                a.authority_name LIKE ? OR 
                p.name LIKE ? OR 
                a.assigned_to_name LIKE ? OR 
                a.remarks LIKE ?
            )"""
            s = f"%{search}%"
            params.extend([s, s, s, s, s, s, s])

        query += " ORDER BY a.id DESC"
        rows = cursor.execute(query, params).fetchall()
        conn.close()
        return jsonify(rows_to_list(rows))

    elif request.method == 'POST':
        data = request.json or {}
        required = ['project_id', 'authority_id', 'approval_type']
        for req in required:
            if not data.get(req):
                conn.close()
                return jsonify({'error': f"Field '{req}' is required"}), 400

        # Auto-generate next approval code
        max_id_row = cursor.execute("SELECT MAX(id) FROM approvals").fetchone()
        next_num = (max_id_row[0] or 0) + 1
        approval_code = f"LGL-2026-{next_num:03d}"

        # Get authority name
        auth_row = cursor.execute("SELECT name, short_name FROM authorities WHERE id = ?", (data['authority_id'],)).fetchone()
        if not auth_row:
            conn.close()
            return jsonify({'error': 'Invalid authority_id'}), 400
        authority_name = auth_row['short_name']

        # Get assigned employee name
        assigned_to_id = data.get('assigned_to_id')
        assigned_to_name = None
        if assigned_to_id:
            user_row = cursor.execute("SELECT name FROM users WHERE id = ?", (assigned_to_id,)).fetchone()
            if user_row:
                assigned_to_name = user_row['name']

        current_status = data.get('current_status', 'Draft')
        cursor.execute("""
            INSERT INTO approvals (
                approval_code, project_id, authority_id, approval_type, authority_name,
                reference_number, submission_date, current_status, assigned_to_id, assigned_to_name,
                assigned_by_name, expected_approval_date, official_deadline, validity_expiry_date,
                renewal_required, renewal_due_date, priority, remarks, fee_amount, challan_number
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            approval_code,
            data['project_id'],
            data['authority_id'],
            data['approval_type'],
            authority_name,
            data.get('reference_number'),
            data.get('submission_date'),
            current_status,
            assigned_to_id,
            assigned_to_name,
            data.get('assigned_by_name', 'Legal Manager'),
            data.get('expected_approval_date'),
            data.get('official_deadline'),
            data.get('validity_expiry_date'),
            1 if data.get('renewal_required') else 0,
            data.get('renewal_due_date'),
            data.get('priority', 'Medium'),
            data.get('remarks', ''),
            float(data.get('fee_amount', 0.0) or 0.0),
            data.get('challan_number')
        ))
        new_id = cursor.lastrowid

        # Activity log
        user_name = data.get('created_by_user', 'Legal Executive')
        user_role = data.get('created_by_role', 'Legal Executive')
        cursor.execute("""
            INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, new_value)
            VALUES (?, ?, ?, ?, 'RECORD_CREATED', ?, ?)
        """, (new_id, data['project_id'], user_name, user_role, f"Created new statutory approval request '{data['approval_type']}' ({approval_code})", current_status))

        # Notification if high priority or has assigned executive
        if assigned_to_name:
            cursor.execute("""
                INSERT INTO notifications (title, message, type, approval_id, project_id)
                VALUES (?, ?, ?, ?, ?)
            """, (
                f"NEW ASSIGNMENT: {approval_code}",
                f"{approval_code} - {data['approval_type']} assigned to {assigned_to_name}.",
                'INFO',
                new_id,
                data['project_id']
            ))

        conn.commit()
        conn.close()
        return jsonify({'success': True, 'id': new_id, 'approval_code': approval_code, 'message': 'Approval record created successfully'}), 201


@app.route('/api/approvals/<int:approval_id>', methods=['GET', 'PUT', 'DELETE'])
def approval_detail(approval_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    approval = cursor.execute("""
        SELECT 
            a.*,
            p.name as project_name, p.code as project_code, p.location as project_location, p.project_manager, p.rera_number as project_rera,
            auth.name as authority_full_name, auth.short_name as authority_short_name, auth.portal_name, auth.contact_email, auth.contact_phone
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE a.id = ?
    """, (approval_id,)).fetchone()

    if not approval:
        conn.close()
        return jsonify({'error': 'Approval record not found'}), 404

    if request.method == 'GET':
        # Get linked documents
        docs = cursor.execute("""
            SELECT * FROM documents WHERE approval_id = ? ORDER BY upload_date DESC
        """, (approval_id,)).fetchall()

        # Get activity logs
        activities = cursor.execute("""
            SELECT * FROM activity_logs WHERE approval_id = ? ORDER BY created_at DESC
        """, (approval_id,)).fetchall()

        # Get verified deadlines
        verified_deadlines = cursor.execute("""
            SELECT * FROM verified_deadlines WHERE approval_id = ? ORDER BY entered_date DESC
        """, (approval_id,)).fetchall()

        res = dict(approval)
        res['documents'] = rows_to_list(docs)
        res['activities'] = rows_to_list(activities)
        res['verified_deadlines'] = rows_to_list(verified_deadlines)

        conn.close()
        return jsonify(res)

    elif request.method == 'PUT':
        data = request.json or {}
        # Track what changed for audit log
        cursor.execute("""
            UPDATE approvals SET
                approval_type = COALESCE(?, approval_type),
                reference_number = COALESCE(?, reference_number),
                submission_date = COALESCE(?, submission_date),
                expected_approval_date = COALESCE(?, expected_approval_date),
                official_deadline = COALESCE(?, official_deadline),
                validity_expiry_date = COALESCE(?, validity_expiry_date),
                renewal_required = COALESCE(?, renewal_required),
                renewal_due_date = COALESCE(?, renewal_due_date),
                priority = COALESCE(?, priority),
                remarks = COALESCE(?, remarks),
                fee_amount = COALESCE(?, fee_amount),
                challan_number = COALESCE(?, challan_number),
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (
            data.get('approval_type'),
            data.get('reference_number'),
            data.get('submission_date'),
            data.get('expected_approval_date'),
            data.get('official_deadline'),
            data.get('validity_expiry_date'),
            1 if data.get('renewal_required') else (0 if data.get('renewal_required') is False else None),
            data.get('renewal_due_date'),
            data.get('priority'),
            data.get('remarks'),
            data.get('fee_amount'),
            data.get('challan_number'),
            approval_id
        ))

        user_name = data.get('updated_by_user', 'System User')
        user_role = data.get('updated_by_role', 'Legal Manager')
        cursor.execute("""
            INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details)
            VALUES (?, ?, ?, ?, 'RECORD_UPDATED', ?)
        """, (approval_id, approval['project_id'], user_name, user_role, f"Updated approval details for {approval['approval_code']}."))

        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Approval record updated successfully'})

    elif request.method == 'DELETE':
        cursor.execute("DELETE FROM approvals WHERE id = ?", (approval_id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'message': 'Approval record deleted successfully'})


# ============================================================================
# 4. WORKFLOW & STATUS TRANSITIONS (ServiceNow Style)
# ============================================================================

@app.route('/api/approvals/<int:approval_id>/status', methods=['PATCH'])
def update_approval_status(approval_id):
    """
    Handles workflow status transitions.
    Accepts: new_status, remarks, user_name, user_role, official_deadline, reference_number, validity_expiry_date
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    approval = cursor.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if not approval:
        conn.close()
        return jsonify({'error': 'Approval not found'}), 404

    data = request.json or {}
    new_status = data.get('new_status')
    valid_statuses = [
        'Draft', 'Documents Pending', 'Ready for Submission', 'Submitted',
        'Under Review', 'Clarification Required', 'Approved', 'Rejected', 'Expired'
    ]
    if new_status not in valid_statuses:
        conn.close()
        return jsonify({'error': f"Invalid status '{new_status}'. Must be one of {valid_statuses}"}), 400

    old_status = approval['current_status']
    user_name = data.get('user_name', 'Legal Executive')
    user_role = data.get('user_role', 'Legal Executive')
    progress_remarks = data.get('remarks', '').strip()

    # Append to existing remarks with timestamp
    updated_remarks = approval['remarks'] or ''
    timestamp_note = f"\n[{today_str()} - {user_name} ({user_role})]: Status changed from {old_status} to {new_status}."
    if progress_remarks:
        timestamp_note += f" Remarks: {progress_remarks}"
    new_remarks = (updated_remarks + timestamp_note).strip()

    # Optional fields updated along with status
    reference_number = data.get('reference_number') or approval['reference_number']
    submission_date = data.get('submission_date') or approval['submission_date']
    official_deadline = data.get('official_deadline') or approval['official_deadline']
    validity_expiry_date = data.get('validity_expiry_date') or approval['validity_expiry_date']

    cursor.execute("""
        UPDATE approvals SET
            current_status = ?,
            remarks = ?,
            reference_number = ?,
            submission_date = ?,
            official_deadline = ?,
            validity_expiry_date = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (new_status, new_remarks, reference_number, submission_date, official_deadline, validity_expiry_date, approval_id))

    # Audit trail
    cursor.execute("""
        INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value)
        VALUES (?, ?, ?, ?, 'STATUS_CHANGE', ?, ?, ?)
    """, (
        approval_id,
        approval['project_id'],
        user_name,
        user_role,
        f"Workflow status changed from '{old_status}' to '{new_status}'. {progress_remarks}",
        old_status,
        new_status
    ))

    # Trigger notifications based on status
    if new_status == 'Clarification Required':
        cursor.execute("""
            INSERT INTO notifications (title, message, type, approval_id, project_id)
            VALUES (?, ?, 'URGENT', ?, ?)
        """, (
            f"CLARIFICATION REQUIRED: {approval['approval_code']}",
            f"{approval['approval_code']} ({approval['approval_type']}) requires query response: {progress_remarks or 'Authority raised query'}",
            approval_id,
            approval['project_id']
        ))
    elif new_status == 'Approved':
        cursor.execute("""
            INSERT INTO notifications (title, message, type, approval_id, project_id)
            VALUES (?, ?, 'SUCCESS', ?, ?)
        """, (
            f"APPROVAL ACCORDED: {approval['approval_code']}",
            f"{approval['approval_code']} ({approval['approval_type']}) has been officially APPROVED!",
            approval_id,
            approval['project_id']
        ))
    elif new_status == 'Rejected':
        cursor.execute("""
            INSERT INTO notifications (title, message, type, approval_id, project_id)
            VALUES (?, ?, 'URGENT', ?, ?)
        """, (
            f"APPLICATION REJECTED: {approval['approval_code']}",
            f"{approval['approval_code']} was rejected by authority. Review shortfall remarks.",
            approval_id,
            approval['project_id']
        ))

    conn.commit()
    conn.close()
    return jsonify({
        'success': True,
        'approval_id': approval_id,
        'old_status': old_status,
        'new_status': new_status,
        'message': f"Status updated to '{new_status}' successfully"
    })


@app.route('/api/approvals/<int:approval_id>/assign', methods=['PATCH'])
def assign_approval(approval_id):
    """Assign or reassign approval to an employee."""
    conn = get_db_connection()
    cursor = conn.cursor()

    approval = cursor.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if not approval:
        conn.close()
        return jsonify({'error': 'Approval not found'}), 404

    data = request.json or {}
    assigned_to_id = data.get('assigned_to_id')
    assigned_by_name = data.get('assigned_by_name', 'Legal Manager')
    user_name = data.get('user_name', 'Legal Manager')
    user_role = data.get('user_role', 'Legal Manager')
    reassign_notes = data.get('remarks', '')

    assigned_to_name = None
    if assigned_to_id:
        u = cursor.execute("SELECT name FROM users WHERE id = ?", (assigned_to_id,)).fetchone()
        if not u:
            conn.close()
            return jsonify({'error': 'Invalid user ID'}), 400
        assigned_to_name = u['name']

    old_assignee = approval['assigned_to_name'] or 'Unassigned'

    cursor.execute("""
        UPDATE approvals SET
            assigned_to_id = ?,
            assigned_to_name = ?,
            assigned_by_name = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (assigned_to_id, assigned_to_name, assigned_by_name, approval_id))

    # Audit log
    details = f"Reassigned from '{old_assignee}' to '{assigned_to_name or 'Unassigned'}'."
    if reassign_notes:
        details += f" Instructions: {reassign_notes}"

    cursor.execute("""
        INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value)
        VALUES (?, ?, ?, ?, 'ASSIGNMENT', ?, ?, ?)
    """, (approval_id, approval['project_id'], user_name, user_role, details, old_assignee, assigned_to_name or 'Unassigned'))

    # Notification
    if assigned_to_name:
        cursor.execute("""
            INSERT INTO notifications (title, message, type, approval_id, project_id)
            VALUES (?, ?, 'INFO', ?, ?)
        """, (
            f"TASK ASSIGNED: {approval['approval_code']}",
            f"{approval['approval_code']} ({approval['approval_type']}) assigned to {assigned_to_name} by {assigned_by_name}.",
            approval_id,
            approval['project_id']
        ))

    conn.commit()
    conn.close()
    return jsonify({
        'success': True,
        'message': f"Assigned to {assigned_to_name or 'Unassigned'} successfully"
    })


@app.route('/api/approvals/<int:approval_id>/internal-review', methods=['POST'])
def internal_review(approval_id):
    """ServiceNow style internal review progression."""
    conn = get_db_connection()
    cursor = conn.cursor()

    approval = cursor.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if not approval:
        conn.close()
        return jsonify({'error': 'Approval not found'}), 404

    data = request.json or {}
    review_status = data.get('internal_review_status', 'Pending Review')
    reviewer_id = data.get('internal_reviewer_id')
    reviewer_name = data.get('internal_reviewer_name', 'Legal Manager')
    comments = data.get('internal_review_comments', '')
    user_name = data.get('user_name', reviewer_name)
    user_role = data.get('user_role', 'Legal Manager')

    cursor.execute("""
        UPDATE approvals SET
            internal_review_status = ?,
            internal_reviewer_id = ?,
            internal_reviewer_name = ?,
            internal_review_comments = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (review_status, reviewer_id, reviewer_name, comments, approval_id))

    cursor.execute("""
        INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, old_value, new_value)
        VALUES (?, ?, ?, ?, 'INTERNAL_REVIEW', ?, ?, ?)
    """, (
        approval_id,
        approval['project_id'],
        user_name,
        user_role,
        f"Internal Review updated to '{review_status}': {comments}",
        approval['internal_review_status'],
        review_status
    ))

    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Internal review status updated'})


# ============================================================================
# 5. DOCUMENT REPOSITORY APIS
# ============================================================================

@app.route('/api/documents', methods=['GET', 'POST'])
def manage_documents():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'GET':
        project_id = request.args.get('project_id')
        approval_id = request.args.get('approval_id')
        category = request.args.get('category')
        authority = request.args.get('authority')
        verification_status = request.args.get('verification_status')
        search = request.args.get('search', '').strip()

        query = """
            SELECT 
                d.*,
                p.name as project_name, p.code as project_code,
                a.approval_code, a.approval_type, a.reference_number
            FROM documents d
            JOIN projects p ON d.project_id = p.id
            LEFT JOIN approvals a ON d.approval_id = a.id
            WHERE 1=1
        """
        params = []

        if project_id:
            query += " AND d.project_id = ?"
            params.append(project_id)
        if approval_id:
            query += " AND d.approval_id = ?"
            params.append(approval_id)
        if category:
            query += " AND d.category = ?"
            params.append(category)
        if authority:
            query += " AND d.authority_name = ?"
            params.append(authority)
        if verification_status:
            query += " AND d.verification_status = ?"
            params.append(verification_status)
        if search:
            query += """ AND (
                d.title LIKE ? OR 
                d.document_code LIKE ? OR 
                p.name LIKE ? OR 
                d.uploaded_by LIKE ? OR 
                d.category LIKE ? OR
                d.authority_name LIKE ?
            )"""
            s = f"%{search}%"
            params.extend([s, s, s, s, s, s])

        query += " ORDER BY d.id DESC"
        rows = cursor.execute(query, params).fetchall()
        conn.close()
        return jsonify(rows_to_list(rows))

    elif request.method == 'POST':
        # Handles both multipart/form-data file uploads and simulated uploads
        project_id = request.form.get('project_id') or (request.json or {}).get('project_id')
        if not project_id:
            conn.close()
            return jsonify({'error': 'project_id is required'}), 400

        title = request.form.get('title') or (request.json or {}).get('title')
        category = request.form.get('category') or (request.json or {}).get('category', 'Supporting Documents')
        approval_id = request.form.get('approval_id') or (request.json or {}).get('approval_id')
        authority_name = request.form.get('authority_name') or (request.json or {}).get('authority_name', '')
        version = request.form.get('version') or (request.json or {}).get('version', 'v1.0')
        uploaded_by = request.form.get('uploaded_by') or (request.json or {}).get('uploaded_by', 'Legal Executive')
        uploaded_by_role = request.form.get('uploaded_by_role') or (request.json or {}).get('uploaded_by_role', 'Legal Executive')

        # Auto-generate document code
        max_doc = cursor.execute("SELECT MAX(id) FROM documents").fetchone()
        next_doc_num = (max_doc[0] or 0) + 1
        doc_code = f"DOC-2026-{next_doc_num:03d}"

        # File handling
        uploaded_file = request.files.get('file')
        if uploaded_file and uploaded_file.filename != '':
            orig_filename = secure_filename(uploaded_file.filename)
            file_ext = orig_filename.rsplit('.', 1)[-1].upper() if '.' in orig_filename else 'PDF'
            saved_filename = f"{doc_code}_{orig_filename}"
            save_path = os.path.join(app.config['UPLOAD_FOLDER'], saved_filename)
            uploaded_file.save(save_path)
            file_size_bytes = os.path.getsize(save_path)
            file_size_str = f"{round(file_size_bytes / (1024*1024), 2)} MB" if file_size_bytes > 1024*1024 else f"{round(file_size_bytes / 1024, 1)} KB"
        else:
            # If simulated document content or no physical file provided
            file_ext = 'PDF'
            saved_filename = f"{doc_code}_{title.replace(' ', '_')[:30]}.pdf"
            save_path = os.path.join(app.config['UPLOAD_FOLDER'], saved_filename)
            simulated_content = f"""PRIDE INFRASTRUCTURE & DEVELOPERS - LEGAL ARCHIVE
Document Code: {doc_code} | Version: {version}
Title: {title}
Category: {category} | Authority: {authority_name}
Uploaded By: {uploaded_by} ({uploaded_by_role})
Date: {today_str()}

This is an authorized statutory compliance record stored in the Legal Approval Management System.
Verification Status: Pending Verification.
"""
            with open(save_path, 'w', encoding='utf-8') as f:
                f.write(simulated_content)
            file_size_str = "1.5 MB"

        cursor.execute("""
            INSERT INTO documents (
                document_code, title, project_id, approval_id, authority_name, category,
                document_type, file_path, file_size, version, uploaded_by, verification_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending')
        """, (
            doc_code,
            title,
            project_id,
            approval_id if approval_id else None,
            authority_name,
            category,
            file_ext,
            saved_filename,
            file_size_str,
            version,
            uploaded_by
        ))
        new_doc_id = cursor.lastrowid

        # Activity log
        cursor.execute("""
            INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, new_value)
            VALUES (?, ?, ?, ?, 'DOCUMENT_UPLOAD', ?, ?)
        """, (
            approval_id if approval_id else None,
            project_id,
            uploaded_by,
            uploaded_by_role,
            f"Uploaded statutory document '{title}' ({doc_code}) in category '{category}'.",
            doc_code
        ))

        conn.commit()
        conn.close()
        return jsonify({
            'success': True,
            'id': new_doc_id,
            'document_code': doc_code,
            'message': 'Document uploaded and registered successfully'
        }), 201


@app.route('/api/documents/<int:doc_id>/download', methods=['GET'])
def download_document(doc_id):
    """Serves the actual file for download."""
    conn = get_db_connection()
    cursor = conn.cursor()
    doc = cursor.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    conn.close()

    if not doc:
        return jsonify({'error': 'Document not found'}), 404

    filename = doc['file_path']
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)

    if not os.path.exists(file_path):
        # Create a mock file on the fly if missing
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(f"Document Code: {doc['document_code']}\nTitle: {doc['title']}\nCategory: {doc['category']}\nProject ID: {doc['project_id']}")

    return send_from_directory(
        app.config['UPLOAD_FOLDER'],
        filename,
        as_attachment=True,
        download_name=f"{doc['document_code']}_{doc['title'].replace(' ', '_')}.txt" if filename.endswith('.pdf') is False else f"{doc['document_code']}_{doc['title'].replace(' ', '_')}.pdf"
    )


@app.route('/api/documents/<int:doc_id>/preview', methods=['GET'])
def preview_document(doc_id):
    """Returns text/preview content of document."""
    conn = get_db_connection()
    cursor = conn.cursor()
    doc = cursor.execute("""
        SELECT d.*, p.name as project_name, a.approval_type, a.reference_number
        FROM documents d
        JOIN projects p ON d.project_id = p.id
        LEFT JOIN approvals a ON d.approval_id = a.id
        WHERE d.id = ?
    """, (doc_id,)).fetchone()
    conn.close()

    if not doc:
        return jsonify({'error': 'Document not found'}), 404

    file_path = os.path.join(app.config['UPLOAD_FOLDER'], doc['file_path'])
    content = ""
    if os.path.exists(file_path):
        try:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
        except Exception:
            content = "Binary file preview not supported directly. Please download the file to inspect in CAD/PDF viewer."
    else:
        content = "Sample document generated for demonstration."

    res = dict(doc)
    res['preview_content'] = content
    return jsonify(res)


@app.route('/api/documents/<int:doc_id>/verify', methods=['PATCH'])
def verify_document(doc_id):
    """Verifies or rejects a document (Legal Manager action)."""
    conn = get_db_connection()
    cursor = conn.cursor()

    doc = cursor.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if not doc:
        conn.close()
        return jsonify({'error': 'Document not found'}), 404

    data = request.json or {}
    status = data.get('verification_status')  # 'Verified' or 'Rejected'
    if status not in ('Verified', 'Rejected', 'Pending'):
        conn.close()
        return jsonify({'error': 'Invalid verification status'}), 400

    verified_by = data.get('verified_by', 'Legal Manager')
    user_role = data.get('user_role', 'Legal Manager')
    remarks = data.get('verification_remarks', '')

    cursor.execute("""
        UPDATE documents SET
            verification_status = ?,
            verified_by = ?,
            verification_date = CURRENT_TIMESTAMP,
            verification_remarks = ?
        WHERE id = ?
    """, (status, verified_by, remarks, doc_id))

    cursor.execute("""
        INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details)
        VALUES (?, ?, ?, ?, 'DOCUMENT_VERIFIED', ?)
    """, (
        doc['approval_id'],
        doc['project_id'],
        verified_by,
        user_role,
        f"Document '{doc['title']}' ({doc['document_code']}) marked as {status}. Remarks: {remarks}"
    ))

    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': f'Document marked as {status}'})


@app.route('/api/documents/<int:doc_id>', methods=['DELETE'])
def delete_document(doc_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Document deleted successfully'})


# ============================================================================
# 6. DEADLINES AND RENEWALS APIS
# ============================================================================

@app.route('/api/deadlines', methods=['GET'])
def get_deadlines():
    """
    Returns prioritized deadlines categorized by:
    - Overdue applications
    - Upcoming statutory deadlines (next 7, 15, 30 days)
    - Approvals awaiting follow-up (>25 days without status update)
    - Certificates approaching expiry & renewals due
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    curr_date = today_str()
    curr_dt = datetime.strptime(curr_date, "%Y-%m-%d")

    # Fetch all active approvals with dates
    rows = cursor.execute("""
        SELECT 
            a.*,
            p.name as project_name, p.code as project_code,
            auth.short_name as authority_short_name, auth.portal_name
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        ORDER BY a.official_deadline ASC
    """).fetchall()

    overdue_list = []
    upcoming_list = []
    followup_list = []
    renewals_list = []

    for r in rows:
        item = dict(r)
        status = item['current_status']

        # 1. Overdue check
        if item.get('official_deadline') and status not in ('Approved', 'Rejected', 'Expired'):
            d_dt = datetime.strptime(item['official_deadline'], "%Y-%m-%d")
            diff = (d_dt - curr_dt).days
            item['days_remaining'] = diff
            if diff < 0:
                item['days_overdue'] = abs(diff)
                item['urgency'] = 'OVERDUE'
                overdue_list.append(item)
            elif diff <= 30:
                item['urgency'] = 'CRITICAL' if diff <= 7 else ('HIGH' if diff <= 15 else 'MEDIUM')
                upcoming_list.append(item)

        # 2. Approvals awaiting follow-up: Submitted without update
        if status in ('Submitted', 'Under Review', 'Clarification Required') and item.get('submission_date'):
            sub_dt = datetime.strptime(item['submission_date'], "%Y-%m-%d")
            sub_days = (curr_dt - sub_dt).days
            if sub_days >= 25:
                item['days_pending_with_authority'] = sub_days
                followup_list.append(item)

        # 3. Renewals and expirations
        if item.get('renewal_required') == 1 or status == 'Expired':
            expiry_date_str = item.get('validity_expiry_date') or item.get('renewal_due_date')
            if expiry_date_str:
                exp_dt = datetime.strptime(expiry_date_str, "%Y-%m-%d")
                exp_diff = (exp_dt - curr_dt).days
                item['days_to_expiry'] = exp_diff
                if exp_diff <= 90 or status == 'Expired':
                    renewals_list.append(item)

    conn.close()

    return jsonify({
        'as_of_date': curr_date,
        'summary': {
            'total_overdue': len(overdue_list),
            'total_upcoming': len(upcoming_list),
            'total_followup_needed': len(followup_list),
            'total_renewals_due': len(renewals_list)
        },
        'overdue_applications': overdue_list,
        'upcoming_deadlines': upcoming_list,
        'awaiting_followup': followup_list,
        'renewals_due': renewals_list
    })


@app.route('/api/deadlines/verify', methods=['POST'])
def add_verified_deadline():
    """
    Section 6 Requirement:
    Allows authorized employees to enter verified official regulatory deadlines with statutory citations.
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    data = request.json or {}
    approval_id = data.get('approval_id')
    act_ref = data.get('statutory_act_reference')
    verified_date = data.get('verified_deadline_date')
    entered_by = data.get('entered_by', 'Legal Manager')
    user_role = data.get('user_role', 'Legal Manager')
    notes = data.get('regulatory_notes', '')

    if not approval_id or not act_ref or not verified_date:
        conn.close()
        return jsonify({'error': 'approval_id, statutory_act_reference, and verified_deadline_date are required'}), 400

    approval = cursor.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if not approval:
        conn.close()
        return jsonify({'error': 'Approval not found'}), 404

    # Update approval's official deadline
    cursor.execute("""
        UPDATE approvals SET official_deadline = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?
    """, (verified_date, approval_id))

    # Record in verified_deadlines
    cursor.execute("""
        INSERT INTO verified_deadlines (approval_id, statutory_act_reference, entered_by, entered_date, verified_deadline_date, regulatory_notes)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (approval_id, act_ref, entered_by, today_str(), verified_date, notes))

    # Audit log
    cursor.execute("""
        INSERT INTO activity_logs (approval_id, project_id, user_name, user_role, action_type, details, new_value)
        VALUES (?, ?, ?, ?, 'DEADLINE_UPDATED', ?, ?)
    """, (
        approval_id,
        approval['project_id'],
        entered_by,
        user_role,
        f"Verified statutory deadline set to {verified_date} based on '{act_ref}'. Notes: {notes}",
        verified_date
    ))

    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Verified statutory deadline recorded successfully'})


# ============================================================================
# 7. REPORTS AND CSV EXPORT APIS
# ============================================================================

@app.route('/api/reports/summary', methods=['GET'])
def get_reports_summary():
    """Generates all 6 analytical reports specified in Section 7."""
    conn = get_db_connection()
    cursor = conn.cursor()
    curr_date = today_str()

    # 1. Project-wise approval status
    proj_report = cursor.execute("""
        SELECT 
            p.id, p.code, p.name, p.status as project_status, p.project_manager,
            COUNT(a.id) as total_approvals,
            SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved,
            SUM(CASE WHEN a.current_status = 'Submitted' THEN 1 ELSE 0 END) as submitted,
            SUM(CASE WHEN a.current_status = 'Under Review' THEN 1 ELSE 0 END) as under_review,
            SUM(CASE WHEN a.current_status = 'Clarification Required' THEN 1 ELSE 0 END) as clarification_req,
            SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected,
            SUM(CASE WHEN a.current_status = 'Expired' THEN 1 ELSE 0 END) as expired,
            SUM(CASE WHEN a.official_deadline < ? AND a.current_status NOT IN ('Approved', 'Rejected', 'Expired') THEN 1 ELSE 0 END) as overdue
        FROM projects p
        LEFT JOIN approvals a ON p.id = a.project_id
        GROUP BY p.id
    """, (curr_date,)).fetchall()

    # 2. Authority-wise approval status
    auth_report = cursor.execute("""
        SELECT 
            auth.id, auth.short_name, auth.name, auth.portal_name,
            COUNT(a.id) as total_approvals,
            SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved,
            SUM(CASE WHEN a.current_status = 'Under Review' THEN 1 ELSE 0 END) as under_review,
            SUM(CASE WHEN a.current_status = 'Clarification Required' THEN 1 ELSE 0 END) as clarification_req,
            SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected,
            SUM(CASE WHEN a.official_deadline < ? AND a.current_status NOT IN ('Approved', 'Rejected', 'Expired') THEN 1 ELSE 0 END) as overdue
        FROM authorities auth
        LEFT JOIN approvals a ON auth.id = a.authority_id
        GROUP BY auth.id
    """, (curr_date,)).fetchall()

    # 3. Pending and Overdue Approvals
    pending_overdue = cursor.execute("""
        SELECT 
            a.id, a.approval_code, a.approval_type, a.reference_number, a.current_status,
            a.submission_date, a.official_deadline, a.priority, a.assigned_to_name,
            p.name as project_name, p.code as project_code,
            auth.short_name as authority_name,
            CASE 
                WHEN a.official_deadline < ? THEN 'Overdue'
                ELSE 'On Track'
            END as deadline_status
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required')
        ORDER BY a.official_deadline ASC
    """, (curr_date,)).fetchall()

    # 4. Employee-wise Assigned Approvals
    emp_report = cursor.execute("""
        SELECT 
            u.id, u.name, u.role, u.department, u.email,
            COUNT(a.id) as total_assigned,
            SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as completed,
            SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending,
            SUM(CASE WHEN a.official_deadline < ? AND a.current_status NOT IN ('Approved', 'Rejected', 'Expired') THEN 1 ELSE 0 END) as overdue
        FROM users u
        LEFT JOIN approvals a ON u.id = a.assigned_to_id
        GROUP BY u.id
    """, (curr_date,)).fetchall()

    # 5. Upcoming Renewals
    renewals_report = cursor.execute("""
        SELECT 
            a.id, a.approval_code, a.approval_type, a.reference_number, a.validity_expiry_date, a.renewal_due_date, a.current_status,
            p.name as project_name, auth.short_name as authority_name, a.assigned_to_name
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE a.renewal_required = 1 OR a.current_status = 'Expired'
        ORDER BY a.validity_expiry_date ASC
    """).fetchall()

    # 6. Approval Completion History
    completion_history = cursor.execute("""
        SELECT 
            a.id, a.approval_code, a.approval_type, a.reference_number, a.submission_date, a.expected_approval_date, a.updated_at,
            p.name as project_name, auth.short_name as authority_name, a.assigned_to_name, a.fee_amount
        FROM approvals a
        JOIN projects p ON a.project_id = p.id
        JOIN authorities auth ON a.authority_id = auth.id
        WHERE a.current_status = 'Approved'
        ORDER BY a.updated_at DESC
    """).fetchall()

    conn.close()

    return jsonify({
        'as_of_date': curr_date,
        'project_report': rows_to_list(proj_report),
        'authority_report': rows_to_list(auth_report),
        'pending_overdue_report': rows_to_list(pending_overdue),
        'employee_report': rows_to_list(emp_report),
        'renewals_report': rows_to_list(renewals_report),
        'completion_history_report': rows_to_list(completion_history)
    })


@app.route('/api/reports/export-csv', methods=['GET'])
def export_csv_report():
    """Exports any selected report to standard RFC-4180 CSV format."""
    report_type = request.args.get('type', 'all_approvals')
    conn = get_db_connection()
    cursor = conn.cursor()
    curr_date = today_str()

    output = io.StringIO()
    writer = csv.writer(output)

    if report_type == 'project_status':
        rows = cursor.execute("""
            SELECT 
                p.code, p.name, p.status, p.project_manager, p.location,
                COUNT(a.id) as total_approvals,
                SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved,
                SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending,
                SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected,
                SUM(CASE WHEN a.official_deadline < ? AND a.current_status NOT IN ('Approved', 'Rejected', 'Expired') THEN 1 ELSE 0 END) as overdue
            FROM projects p
            LEFT JOIN approvals a ON p.id = a.project_id
            GROUP BY p.id
        """, (curr_date,)).fetchall()
        writer.writerow(['Project Code', 'Project Name', 'Project Status', 'Project Manager', 'Location', 'Total Approvals', 'Approved', 'Pending', 'Rejected', 'Overdue'])
        for r in rows:
            writer.writerow([r['code'], r['name'], r['status'], r['project_manager'], r['location'], r['total_approvals'], r['approved'], r['pending'], r['rejected'], r['overdue']])
        filename = f"Project_Approval_Status_{curr_date}.csv"

    elif report_type == 'authority_status':
        rows = cursor.execute("""
            SELECT 
                auth.short_name, auth.name, auth.portal_name,
                COUNT(a.id) as total_approvals,
                SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as approved,
                SUM(CASE WHEN a.current_status = 'Under Review' THEN 1 ELSE 0 END) as under_review,
                SUM(CASE WHEN a.current_status = 'Clarification Required' THEN 1 ELSE 0 END) as clarification_req,
                SUM(CASE WHEN a.current_status = 'Rejected' THEN 1 ELSE 0 END) as rejected
            FROM authorities auth
            LEFT JOIN approvals a ON auth.id = a.authority_id
            GROUP BY auth.id
        """).fetchall()
        writer.writerow(['Authority Code', 'Authority Name', 'Portal', 'Total Applications', 'Approved', 'Under Review', 'Clarification Required', 'Rejected'])
        for r in rows:
            writer.writerow([r['short_name'], r['name'], r['portal_name'], r['total_approvals'], r['approved'], r['under_review'], r['clarification_req'], r['rejected']])
        filename = f"Authority_Approval_Status_{curr_date}.csv"

    elif report_type == 'pending_overdue':
        rows = cursor.execute("""
            SELECT 
                a.approval_code, p.name as project_name, auth.short_name as authority, a.approval_type,
                a.reference_number, a.current_status, a.priority, a.assigned_to_name, a.submission_date, a.official_deadline
            FROM approvals a
            JOIN projects p ON a.project_id = p.id
            JOIN authorities auth ON a.authority_id = auth.id
            WHERE a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required')
            ORDER BY a.official_deadline ASC
        """).fetchall()
        writer.writerow(['Approval Code', 'Project', 'Authority', 'Approval Type', 'Reference Number', 'Current Status', 'Priority', 'Assigned To', 'Submission Date', 'Official Deadline'])
        for r in rows:
            writer.writerow([r['approval_code'], r['project_name'], r['authority'], r['approval_type'], r['reference_number'], r['current_status'], r['priority'], r['assigned_to_name'], r['submission_date'], r['official_deadline']])
        filename = f"Pending_and_Overdue_Approvals_{curr_date}.csv"

    elif report_type == 'employee_assigned':
        rows = cursor.execute("""
            SELECT 
                u.name, u.role, u.department, u.email,
                COUNT(a.id) as total_assigned,
                SUM(CASE WHEN a.current_status = 'Approved' THEN 1 ELSE 0 END) as completed,
                SUM(CASE WHEN a.current_status IN ('Draft', 'Documents Pending', 'Ready for Submission', 'Submitted', 'Under Review', 'Clarification Required') THEN 1 ELSE 0 END) as pending
            FROM users u
            LEFT JOIN approvals a ON u.id = a.assigned_to_id
            GROUP BY u.id
        """).fetchall()
        writer.writerow(['Employee Name', 'Role', 'Department', 'Email', 'Total Assigned', 'Completed', 'Pending'])
        for r in rows:
            writer.writerow([r['name'], r['role'], r['department'], r['email'], r['total_assigned'], r['completed'], r['pending']])
        filename = f"Employee_Assigned_Approvals_{curr_date}.csv"

    else:
        # Default: All Approvals
        rows = cursor.execute("""
            SELECT 
                a.approval_code, p.code as project_code, p.name as project_name,
                auth.short_name as authority, a.approval_type, a.reference_number,
                a.submission_date, a.current_status, a.priority, a.assigned_to_name,
                a.expected_approval_date, a.official_deadline, a.validity_expiry_date,
                a.renewal_required, a.fee_amount, a.remarks
            FROM approvals a
            JOIN projects p ON a.project_id = p.id
            JOIN authorities auth ON a.authority_id = auth.id
            ORDER BY a.id ASC
        """).fetchall()
        writer.writerow([
            'Approval Code', 'Project Code', 'Project Name', 'Authority', 'Approval Type',
            'Reference Number', 'Submission Date', 'Current Status', 'Priority', 'Assigned To',
            'Expected Approval Date', 'Official Deadline', 'Validity Expiry Date', 'Renewal Required',
            'Govt Fee (INR)', 'Remarks'
        ])
        for r in rows:
            writer.writerow([
                r['approval_code'], r['project_code'], r['project_name'], r['authority'],
                r['approval_type'], r['reference_number'], r['submission_date'], r['current_status'],
                r['priority'], r['assigned_to_name'], r['expected_approval_date'], r['official_deadline'],
                r['validity_expiry_date'], 'Yes' if r['renewal_required'] else 'No', r['fee_amount'], r['remarks']
            ])
        filename = f"All_Statutory_Approvals_Master_{curr_date}.csv"

    conn.close()

    csv_data = output.getvalue()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment;filename={filename}"}
    )


# ============================================================================
# 8. USERS, AUTHORITIES & SETTINGS APIS
# ============================================================================

@app.route('/api/users', methods=['GET', 'POST'])
def manage_users():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'GET':
        rows = cursor.execute("""
            SELECT 
                u.*,
                COUNT(a.id) as active_assigned_count
            FROM users u
            LEFT JOIN approvals a ON u.id = a.assigned_to_id AND a.current_status NOT IN ('Approved', 'Rejected')
            GROUP BY u.id
            ORDER BY u.id ASC
        """).fetchall()
        conn.close()
        return jsonify(rows_to_list(rows))

    elif request.method == 'POST':
        data = request.json or {}
        if not data.get('name') or not data.get('email') or not data.get('role'):
            conn.close()
            return jsonify({'error': 'name, email, and role are required'}), 400

        try:
            # Generate initials
            parts = data['name'].strip().split()
            avatar = ''.join(p[0].upper() for p in parts[:2])
            cursor.execute("""
                INSERT INTO users (name, email, role, department, avatar, phone)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                data['name'].strip(),
                data['email'].strip(),
                data['role'],
                data.get('department', 'Legal & Regulatory Compliance'),
                avatar,
                data.get('phone', '')
            ))
            new_id = cursor.lastrowid
            conn.commit()
            conn.close()
            return jsonify({'success': True, 'id': new_id, 'message': 'User added successfully'}), 201
        except sqlite3.IntegrityError:
            conn.close()
            return jsonify({'error': 'Email address already exists'}), 400


@app.route('/api/authorities', methods=['GET'])
def get_authorities():
    conn = get_db_connection()
    cursor = conn.cursor()
    rows = cursor.execute("""
        SELECT auth.*, COUNT(a.id) as approvals_count
        FROM authorities auth
        LEFT JOIN approvals a ON auth.id = a.authority_id
        GROUP BY auth.id
        ORDER BY auth.id ASC
    """).fetchall()
    conn.close()
    return jsonify(rows_to_list(rows))


@app.route('/api/notifications', methods=['GET'])
def get_notifications():
    conn = get_db_connection()
    cursor = conn.cursor()
    rows = cursor.execute("""
        SELECT n.*, a.approval_code, p.name as project_name
        FROM notifications n
        LEFT JOIN approvals a ON n.approval_id = a.id
        LEFT JOIN projects p ON n.project_id = p.id
        ORDER BY n.created_at DESC
        LIMIT 30
    """).fetchall()
    unread_count = cursor.execute("SELECT COUNT(*) FROM notifications WHERE is_read = 0").fetchone()[0]
    conn.close()
    return jsonify({'notifications': rows_to_list(rows), 'unread_count': unread_count})


@app.route('/api/notifications/<int:notif_id>/read', methods=['PATCH'])
def mark_notification_read(notif_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notif_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/api/notifications/mark-all-read', methods=['POST'])
def mark_all_notifications_read():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE notifications SET is_read = 1")
    conn.commit()
    conn.close()
    return jsonify({'success': True})


# ============================================================================
# 9. MAIN WEB SHELL ROUTE
# ============================================================================

@app.route('/')
def index():
    """Serves the main enterprise single-page application."""
    return render_template('index.html')


if __name__ == '__main__':
    init_db()
    # Runs locally on port 5000
    app.run(host='127.0.0.1', port=5000, debug=True)
