"""
Routes for manual priority changes, expedite requests and certificate renewals, plus the
read helpers app.py uses to put the same data into the approval detail.

Who may do what (enforced here and by auth.ACCESS_RULES)
  * Everyone signed in can read.
  * Legal Manager can act on any approval. A Legal Executive only on approvals assigned to
    them (deny_unless_assignee).
  * An expedite request from an executive waits for a Legal Manager to approve or reject it.
    A request from a Legal Manager takes effect at once.
  * Renewals: the same people can start a renewal and move it through its stages.

Every change is written to the activity log with the signed-in user, and the people connected
to the approval are notified in the app. Nothing here touches the original database; the
application refuses to start against it.
"""
import sqlite3
from datetime import timedelta

from flask import Blueprint, g, jsonify, request

from auth import CASE_WORKERS, forbidden, deny_unless_assignee, is_privileged
from database import RENEWAL_ACTIVE_STATUSES, get_db_connection
from notifications import app_today, approval_recipients, create_notifications, decision_maker_ids, load_users
from workflow import (
    CLOSED_STATUSES, DEFAULT_LEAD_PERIOD, PRIORITIES, _apply_priority, _renewal_filed,
    AUTO_PRIORITY, base_priority_of, describe_transitions, indefinite_article, is_manual_priority,
    lead_period_of, log_activity,
    parse_date, preparation_should_begin, recalculate_priority, recommended_renewal_due_date,
)

lifecycle_bp = Blueprint('lifecycle', __name__)

MAX_REASON_LENGTH = 1000
MIN_REASON_LENGTH = 5

# Renewal workflow: every allowed move. Approved, Rejected and Cancelled are final.
RENEWAL_TRANSITIONS = {
    'Initiated': ('Submitted', 'Cancelled'),
    'Submitted': ('Under Review', 'Clarification Required', 'Approved', 'Rejected'),
    'Under Review': ('Clarification Required', 'Approved', 'Rejected'),
    'Clarification Required': ('Under Review', 'Submitted', 'Approved', 'Rejected'),
    'Approved': (),
    'Rejected': (),
    'Cancelled': (),
}
RENEWAL_REMARKS_REQUIRED = ('Clarification Required', 'Rejected', 'Cancelled')
# Fallback when an approval has no stored authority lead period (matches workflow.DEFAULT_LEAD_PERIOD).
DEFAULT_RENEWAL_LEAD_DAYS = DEFAULT_LEAD_PERIOD


def _err(message, status, **extra):
    body = {'error': message}
    body.update(extra)
    return jsonify(body), status


def _clean(value, limit=None):
    text = value.strip() if isinstance(value, str) else ''
    return text[:limit] if limit else text


def _today():
    return app_today()


def _get_approval(conn, approval_id):
    return conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()


def _can_act(approval):
    """True when the current user may change this approval (Legal Manager, or its assignee)."""
    return deny_unless_assignee(approval) is None


def _read_date(data, field):
    """(date text or None, error response or None). Empty and missing values are None."""
    raw = data.get(field)
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, None
    parsed = parse_date(raw) if isinstance(raw, str) else None
    if parsed is None:
        return None, _err(f"Invalid date for '{field}': {raw!r}. Use the format YYYY-MM-DD.", 400, field=field)
    return parsed.isoformat(), None


def _notify(conn, approval, title, message, kind, today, extra_ids=(), decision_makers=False):
    users = load_users(conn)
    recipients = set(approval_recipients(approval, users, conn=conn)) | set(extra_ids)
    if decision_makers:
        recipients |= decision_maker_ids(users)
    return create_notifications(conn, approval['id'], approval['project_id'], title, message, kind, recipients, today=today)


# ============================================================================
# Workflow description (drives the status form)
# ============================================================================
@lifecycle_bp.route('/api/approvals/<int:approval_id>/workflow', methods=['GET'])
def approval_workflow(approval_id):
    conn = get_db_connection()
    try:
        approval = _get_approval(conn, approval_id)
        if approval is None:
            return _err('Approval record not found', 404)
        return jsonify({
            'approval_id': approval_id,
            'current_status': approval['current_status'],
            'can_modify': _can_act(approval),
            'internal_review_status': approval['internal_review_status'] or 'None',
            'transitions': describe_transitions(conn, approval, g.user['role']),
        })
    finally:
        conn.close()


# ============================================================================
# Manual priority
# ============================================================================
@lifecycle_bp.route('/api/approvals/<int:approval_id>/priority', methods=['PATCH'])
def set_priority(approval_id):
    """Set the priority a person wants: their choice then stands over the dates, higher or lower.
    'Auto' hands the priority back to the dates."""
    conn = get_db_connection()
    try:
        approval = _get_approval(conn, approval_id)
        if approval is None:
            return _err('Approval record not found', 404)
        denied = deny_unless_assignee(approval)
        if denied:
            return denied

        data = request.get_json(silent=True) or {}
        priority = data.get('priority')
        to_auto = priority == AUTO_PRIORITY
        if not to_auto and priority not in PRIORITIES:
            return _err(f"Priority must be Auto or one of {', '.join(PRIORITIES)}.", 400, field='priority')
        reason = _clean(data.get('reason'), MAX_REASON_LENGTH)
        if len(reason) < 3:
            return _err('Give a reason for the priority change.', 400, field='reason')
        if approval['current_status'] in CLOSED_STATUSES:
            return _err(f"The priority of {indefinite_article(approval['current_status'])} {approval['current_status']} approval cannot be changed.", 409)
        if approval['expedited'] and priority != 'Critical':
            return _err('This case has been expedited and stays Critical until it is closed.', 409)

        old_effective = approval['priority']
        manual = is_manual_priority(approval)
        if to_auto and not manual:
            return _err('The priority is already set automatically from the dates.', 409)
        if not to_auto and manual and priority == base_priority_of(approval):
            return _err(f'The priority is already {priority}.', 409)

        today = _today()
        if to_auto:
            conn.execute("UPDATE approvals SET priority_manual = 0, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                         (approval_id,))
        else:
            conn.execute("UPDATE approvals SET base_priority = ?, priority_manual = 1, updated_at = CURRENT_TIMESTAMP "
                         "WHERE id = ?", (priority, approval_id))
        row = _get_approval(conn, approval_id)
        outcome = _apply_priority(conn, row, today, _renewal_filed(conn, approval_id), notify=False, log=False)
        if to_auto:
            details = (f"Priority handed back to the dates: {old_effective} → {outcome['new']}. Reason: {reason}")
        else:
            details = f"Priority set manually from {old_effective} to {outcome['new']}. Reason: {reason}"
        log_activity(conn, approval, g.user['name'], g.user['role'], 'PRIORITY_CHANGED', details,
                     old_effective, outcome['new'])
        conn.commit()
        fresh = _get_approval(conn, approval_id)
        return jsonify({
            'success': True, 'priority': fresh['priority'], 'base_priority': fresh['base_priority'],
            'priority_manual': bool(fresh['priority_manual']),
            'priority_reason': fresh['priority_reason'], 'requested': priority,
            'message': (f"Priority is now set from the dates ({fresh['priority']})." if to_auto
                        else f"Priority set to {fresh['priority']}."),
        })
    finally:
        conn.close()


# ============================================================================
# Expedite requests
# ============================================================================
def _with_location_scope(conn, sql, alias='p'):
    """Append the signed-in user's location / city scope (projects alias) to a WHERE 1=1 query."""
    from locations import ensure_location_schema, projects_location_clause
    ensure_location_schema(conn)
    loc_sql, loc_params = projects_location_clause(conn, g.user['id'], g.user['role'], alias=alias)
    return sql + loc_sql, list(loc_params)


def expedite_requests_for(conn, approval_id):
    rows = conn.execute("SELECT * FROM expedite_requests WHERE approval_id = ? ORDER BY id DESC",
                        (approval_id,)).fetchall()
    return [dict(r) for r in rows]


def _expedite_state(conn, approval):
    """Whether this user may request an expedite now, and why not otherwise."""
    if approval['current_status'] in CLOSED_STATUSES:
        return False, f"{indefinite_article(approval['current_status']).capitalize()} {approval['current_status']} approval cannot be expedited."
    if approval['expedited']:
        return False, 'This case has already been expedited.'
    if conn.execute("SELECT 1 FROM expedite_requests WHERE approval_id = ? AND status = 'Pending'",
                    (approval['id'],)).fetchone():
        return False, 'An expedite request is already waiting for a decision.'
    if g.user['role'] not in CASE_WORKERS:
        return False, 'Your role cannot request an expedite.'
    if not _can_act(approval):
        return False, 'Only the assigned employee or a Legal Manager can request an expedite.'
    return True, None


def _approve_expedite(conn, approval, request_row_id, requester, decider, remarks, today):
    """Make the case Critical and mark the request approved. Runs in the caller's transaction."""
    previous = approval['priority']
    previous_base = base_priority_of(approval)    # restored when the approval closes
    conn.execute("""
        UPDATE approvals SET base_priority = 'Critical', expedited = 1, expedited_at = CURRENT_TIMESTAMP,
               updated_at = CURRENT_TIMESTAMP WHERE id = ?
    """, (approval['id'],))
    recalculate_priority(conn, approval['id'], today, log=False)
    conn.execute("""
        UPDATE expedite_requests SET status = 'Approved', decided_by_id = ?, decided_by_name = ?,
               decided_by_role = ?, decided_at = CURRENT_TIMESTAMP, decision_remarks = ?,
               previous_priority = ?, previous_base_priority = ?, resulting_priority = 'Critical'
        WHERE id = ?
    """, (decider['id'], decider['name'], decider['role'], remarks, previous, previous_base, request_row_id))
    log_activity(conn, approval, decider['name'], decider['role'], 'EXPEDITE_APPROVED',
                 f"Case expedited and raised to Critical priority (was {previous}). {remarks}".strip(),
                 previous, 'Critical')
    _notify(conn, approval, f"CASE EXPEDITED: {approval['approval_code']}",
            f"{approval['approval_code']} ({approval['approval_type']}) has been expedited and is now Critical priority. "
            f"Requested by {requester['name']}; approved by {decider['name']}. {remarks}".strip(),
            'URGENT', today, extra_ids=[requester['id']] if requester.get('id') else [])


@lifecycle_bp.route('/api/approvals/<int:approval_id>/expedite', methods=['GET', 'POST'])
def approval_expedite(approval_id):
    conn = get_db_connection()
    try:
        approval = _get_approval(conn, approval_id)
        if approval is None:
            return _err('Approval record not found', 404)

        if request.method == 'GET':
            can_request, why_not = _expedite_state(conn, approval)
            requests_ = expedite_requests_for(conn, approval_id)
            return jsonify({
                'requests': requests_,
                'pending': next((r for r in requests_ if r['status'] == 'Pending'), None),
                'expedited': bool(approval['expedited']),
                'can_request': can_request,
                'cannot_request_reason': why_not,
                'can_decide': is_privileged(),
            })

        denied = deny_unless_assignee(approval)
        if denied:
            return denied
        data = request.get_json(silent=True) or {}
        reason = _clean(data.get('reason'), MAX_REASON_LENGTH + 1)
        if len(reason) < MIN_REASON_LENGTH:
            return _err(f'Explain why this case must be expedited (at least {MIN_REASON_LENGTH} characters).',
                        400, field='reason')
        if len(reason) > MAX_REASON_LENGTH:
            return _err(f'The reason must be {MAX_REASON_LENGTH} characters or fewer.', 400, field='reason')
        requested_date, bad = _read_date(data, 'requested_date')
        if bad:
            return bad
        today = _today()
        if requested_date and requested_date < today.isoformat():
            return _err('The requested date cannot be in the past.', 400, field='requested_date')
        can_request, why_not = _expedite_state(conn, approval)
        if not can_request:
            return _err(why_not, 409)

        user = g.user
        try:
            cur = conn.execute("""
                INSERT INTO expedite_requests (approval_id, requested_by_id, requested_by_name, requested_by_role,
                                               reason, requested_date, status)
                VALUES (?, ?, ?, ?, ?, ?, 'Pending')
            """, (approval_id, user['id'], user['name'], user['role'], reason, requested_date))
        except sqlite3.IntegrityError:
            conn.rollback()
            return _err('An expedite request is already waiting for a decision.', 409)
        request_id = cur.lastrowid
        when = f" Needed by {requested_date}." if requested_date else ''
        log_activity(conn, approval, user['name'], user['role'], 'EXPEDITE_REQUESTED',
                     f"Expedite requested. Reason: {reason}.{when}")

        if is_privileged():
            # A Legal Manager decides for themselves: the request is approved at once.
            _approve_expedite(conn, approval, request_id, {'id': user['id'], 'name': user['name']}, user,
                              f"Expedited directly by {user['name']} ({user['role']}).", today)
            message = 'Case expedited. It is now Critical priority.'
            outcome = 'Approved'
        else:
            _notify(conn, approval, f"EXPEDITE REQUESTED: {approval['approval_code']}",
                    f"{user['name']} asks to expedite {approval['approval_code']} ({approval['approval_type']}). "
                    f"Reason: {reason}.{when}", 'WARNING', today, decision_makers=True)
            message = 'Expedite request sent to the Legal Manager for a decision.'
            outcome = 'Pending'
        conn.commit()
        return jsonify({'success': True, 'id': request_id, 'status': outcome, 'message': message}), 201
    finally:
        conn.close()


@lifecycle_bp.route('/api/expedite-requests', methods=['GET'])
def list_expedite_requests():
    status = request.args.get('status')
    conn = get_db_connection()
    try:
        sql = """
            SELECT e.*, a.approval_code, a.approval_type, a.priority, a.current_status, a.assigned_to_name,
                   a.official_deadline, p.name AS project_name
            FROM expedite_requests e
            JOIN approvals a ON a.id = e.approval_id
            JOIN projects p ON p.id = a.project_id
            WHERE 1=1
        """
        sql, params = _with_location_scope(conn, sql)
        if status:
            sql += " AND e.status = ?"
            params.append(status)
        sql += " ORDER BY e.id DESC"
        return jsonify([dict(r) for r in conn.execute(sql, params).fetchall()])
    finally:
        conn.close()


@lifecycle_bp.route('/api/expedite-requests/<int:request_id>', methods=['PATCH'])
def decide_expedite_request(request_id):
    """action = approve | reject (Legal Manager) or cancel (the requester, or a manager)."""
    conn = get_db_connection()
    try:
        req = conn.execute("SELECT * FROM expedite_requests WHERE id = ?", (request_id,)).fetchone()
        if req is None:
            return _err('Expedite request not found', 404)
        approval = _get_approval(conn, req['approval_id'])
        data = request.get_json(silent=True) or {}
        action = data.get('action')
        remarks = _clean(data.get('remarks'), MAX_REASON_LENGTH)
        user = g.user
        if action not in ('approve', 'reject', 'cancel'):
            return _err("action must be 'approve', 'reject' or 'cancel'.", 400, field='action')
        if action in ('approve', 'reject') and not is_privileged():
            return forbidden('Only a Legal Manager can decide an expedite request.')
        if action == 'cancel' and not (is_privileged() or req['requested_by_id'] == user['id']):
            return forbidden('Only the person who made the request, or a Legal Manager, can cancel it.')
        if req['status'] != 'Pending':
            return _err(f"This request has already been {req['status'].lower()}.", 409)
        today = _today()

        if action == 'approve':
            if approval['current_status'] in CLOSED_STATUSES:
                return _err(f"The approval is {approval['current_status']}, so it can no longer be expedited.", 409)
            _approve_expedite(conn, approval, request_id, {'id': req['requested_by_id'], 'name': req['requested_by_name']},
                              user, remarks or f"Approved by {user['name']}.", today)
            message = 'Expedite approved. The case is now Critical priority.'
        elif action == 'reject':
            if len(remarks) < 3:
                return _err('Give a reason for rejecting the request.', 400, field='remarks')
            conn.execute("""
                UPDATE expedite_requests SET status = 'Rejected', decided_by_id = ?, decided_by_name = ?,
                       decided_by_role = ?, decided_at = CURRENT_TIMESTAMP, decision_remarks = ?
                WHERE id = ?
            """, (user['id'], user['name'], user['role'], remarks, request_id))
            log_activity(conn, approval, user['name'], user['role'], 'EXPEDITE_REJECTED',
                         f"Expedite request declined. {remarks}")
            _notify(conn, approval, f"EXPEDITE DECLINED: {approval['approval_code']}",
                    f"The expedite request for {approval['approval_code']} was declined by {user['name']}: {remarks}",
                    'INFO', today, extra_ids=[req['requested_by_id']] if req['requested_by_id'] else [])
            message = 'Expedite request rejected.'
        else:
            conn.execute("""
                UPDATE expedite_requests SET status = 'Cancelled', decided_by_id = ?, decided_by_name = ?,
                       decided_by_role = ?, decided_at = CURRENT_TIMESTAMP, decision_remarks = ?
                WHERE id = ?
            """, (user['id'], user['name'], user['role'], remarks or 'Cancelled.', request_id))
            log_activity(conn, approval, user['name'], user['role'], 'EXPEDITE_CANCELLED',
                         f"Expedite request cancelled. {remarks}".strip())
            message = 'Expedite request cancelled.'
        conn.commit()
        return jsonify({'success': True, 'message': message})
    finally:
        conn.close()


# ============================================================================
# Renewals
# ============================================================================
def _renewal_documents(conn, renewal_id):
    rows = conn.execute("""
        SELECT id, document_code, title, category, document_type, file_size, verification_status, upload_date
        FROM documents WHERE renewal_id = ? ORDER BY id DESC
    """, (renewal_id,)).fetchall()
    return [dict(r) for r in rows]


def renewals_for(conn, approval_id):
    rows = conn.execute("SELECT * FROM renewals WHERE approval_id = ? ORDER BY id DESC", (approval_id,)).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item['documents'] = _renewal_documents(conn, r['id'])
        item['allowed_next_statuses'] = list(RENEWAL_TRANSITIONS.get(r['status'], ()))
        out.append(item)
    return out


def _renewal_eligibility(conn, approval):
    """(eligible, reason) for starting a renewal, by the approval's state and the user's role."""
    if approval['current_status'] not in ('Approved', 'Expired'):
        return False, 'Only an Approved or Expired certificate can be renewed.'
    active = conn.execute("SELECT renewal_code FROM renewals WHERE approval_id = ? AND status IN (%s)" %
                          ','.join('?' * len(RENEWAL_ACTIVE_STATUSES)), (approval['id'], *RENEWAL_ACTIVE_STATUSES)).fetchone()
    if active:
        return False, f"Renewal {active['renewal_code']} is already in progress."
    if g.user['role'] not in CASE_WORKERS:
        return False, 'Your role cannot start a renewal.'
    if not _can_act(approval):
        return False, 'Only the assigned employee or a Legal Manager can start a renewal.'
    return True, None


@lifecycle_bp.route('/api/approvals/<int:approval_id>/renewals', methods=['GET', 'POST'])
def approval_renewals(approval_id):
    conn = get_db_connection()
    try:
        approval = _get_approval(conn, approval_id)
        if approval is None:
            return _err('Approval record not found', 404)

        if request.method == 'GET':
            eligible, why_not = _renewal_eligibility(conn, approval)
            items = renewals_for(conn, approval_id)
            lead_value, lead_unit = lead_period_of(approval)
            recommended = recommended_renewal_due_date(
                approval['validity_expiry_date'], lead_value, lead_unit)
            return jsonify({
                'renewals': items,
                'active': next((r for r in items if r['status'] in RENEWAL_ACTIVE_STATUSES), None),
                'can_start': eligible,
                'cannot_start_reason': why_not,
                'can_modify': _can_act(approval),
                'approval': {
                    'id': approval['id'], 'approval_code': approval['approval_code'],
                    'approval_type': approval['approval_type'], 'current_status': approval['current_status'],
                    'validity_expiry_date': approval['validity_expiry_date'],
                    'renewal_due_date': approval['renewal_due_date'],
                    'renewal_required': approval['renewal_required'],
                    'authority_lead_period': lead_value if lead_value is not None else approval['authority_lead_period'],
                    'authority_lead_unit': lead_unit,
                    'recommended_renewal_due_date': recommended,
                    'preparation_should_begin': preparation_should_begin(approval, _today()),
                },
            })

        denied = deny_unless_assignee(approval)
        if denied:
            return denied
        eligible, why_not = _renewal_eligibility(conn, approval)
        if not eligible:
            return _err(why_not, 409)
        data = request.get_json(silent=True) or {}
        today = _today()
        applied_on, bad = _read_date(data, 'renewal_application_date')
        if bad:
            return bad
        applied_on = applied_on or today.isoformat()
        remarks = _clean(data.get('remarks'), MAX_REASON_LENGTH)
        user = g.user

        cycle = conn.execute("SELECT COUNT(*) FROM renewals WHERE approval_id = ?", (approval_id,)).fetchone()[0] + 1
        try:
            cur = conn.execute("""
                INSERT INTO renewals (renewal_code, approval_id, cycle_number, status, renewal_application_date,
                                      previous_validity_expiry_date, previous_renewal_due_date, remarks,
                                      initiated_by_id, initiated_by_name)
                VALUES (?, ?, ?, 'Initiated', ?, ?, ?, ?, ?, ?)
            """, (f"PENDING-{approval_id}-{cycle}", approval_id, cycle, applied_on, approval['validity_expiry_date'],
                  approval['renewal_due_date'], remarks, user['id'], user['name']))
        except sqlite3.IntegrityError:
            conn.rollback()
            return _err('A renewal is already in progress for this approval.', 409)
        renewal_id = cur.lastrowid
        code = f"REN-2026-{renewal_id:03d}"
        conn.execute("UPDATE renewals SET renewal_code = ? WHERE id = ?", (code, renewal_id))
        # An approval that is being renewed is, by definition, tracked for renewal.
        conn.execute("UPDATE approvals SET renewal_required = 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (approval_id,))
        log_activity(conn, approval, user['name'], user['role'], 'RENEWAL_INITIATED',
                     f"Renewal {code} (cycle {cycle}) started; application date {applied_on}. "
                     f"Current validity expiry: {approval['validity_expiry_date'] or 'not set'}. {remarks}".strip(),
                     None, 'Initiated')
        _notify(conn, approval, f"RENEWAL STARTED: {approval['approval_code']}",
                f"Renewal {code} for {approval['approval_type']} was started by {user['name']}.", 'INFO', today)
        conn.commit()
        return jsonify({'success': True, 'id': renewal_id, 'renewal_code': code,
                        'message': f'Renewal {code} started.'}), 201
    finally:
        conn.close()


@lifecycle_bp.route('/api/renewals', methods=['GET'])
def list_renewals():
    status = request.args.get('status')
    conn = get_db_connection()
    try:
        sql = """
            SELECT r.*, a.approval_code, a.approval_type, a.current_status AS approval_status,
                   a.assigned_to_name, p.name AS project_name, CASE WHEN auth.code = 'CUSTOM' THEN COALESCE(NULLIF(a.authority_name, ''), auth.short_name) ELSE auth.short_name END AS authority_short_name
            FROM renewals r
            JOIN approvals a ON a.id = r.approval_id
            JOIN projects p ON p.id = a.project_id
            JOIN authorities auth ON auth.id = a.authority_id
            WHERE 1=1
        """
        sql, params = _with_location_scope(conn, sql)
        if status:
            sql += " AND r.status = ?"
            params.append(status)
        sql += " ORDER BY r.id DESC"
        return jsonify([dict(r) for r in conn.execute(sql, params).fetchall()])
    finally:
        conn.close()


@lifecycle_bp.route('/api/renewals/<int:renewal_id>/status', methods=['PATCH'])
def update_renewal_status(renewal_id):
    """Move a renewal to its next stage, and/or record its details (submission date, authority
    reference, fees). Approving a renewal installs the new validity dates on the approval."""
    conn = get_db_connection()
    try:
        renewal = conn.execute("SELECT * FROM renewals WHERE id = ?", (renewal_id,)).fetchone()
        if renewal is None:
            return _err('Renewal not found', 404)
        approval = _get_approval(conn, renewal['approval_id'])
        denied = deny_unless_assignee(approval)
        if denied:
            return denied

        data = request.get_json(silent=True) or {}
        user = g.user
        today = _today()
        current = renewal['status']
        new_status = data.get('new_status') or current
        remarks = _clean(data.get('remarks'), MAX_REASON_LENGTH)

        if new_status not in RENEWAL_TRANSITIONS:
            return _err(f"Invalid renewal status '{new_status}'.", 400, field='new_status')
        if current not in RENEWAL_ACTIVE_STATUSES:
            return _err(f"Renewal {renewal['renewal_code']} is {current} and can no longer be changed.", 409)
        moving = new_status != current
        if moving and new_status not in RENEWAL_TRANSITIONS[current]:
            nxt = ', '.join(RENEWAL_TRANSITIONS[current]) or 'none'
            return _err(f"A renewal that is {current} cannot move to {new_status}. Allowed next steps: {nxt}.", 409)

        # Optional detail fields
        values = {}
        for field in ('renewal_application_date', 'submission_date', 'new_validity_expiry_date',
                      'new_renewal_due_date', 'decision_date'):
            value, bad = _read_date(data, field)
            if bad:
                return bad
            if value:
                values[field] = value
        reference = _clean(data.get('authority_reference_number'), 100)
        challan = _clean(data.get('challan_number'), 100)
        fee = data.get('fee_amount')
        if fee not in (None, ''):
            try:
                fee = float(fee)
                if fee < 0:
                    raise ValueError
            except (TypeError, ValueError):
                return _err('Fee amount must be a number, zero or more.', 400, field='fee_amount')
        else:
            fee = None

        merged = {
            'submission_date': values.get('submission_date') or renewal['submission_date'],
            'authority_reference_number': reference or renewal['authority_reference_number'],
        }

        if moving and new_status in RENEWAL_REMARKS_REQUIRED and len(remarks) < 3:
            return _err(f"Remarks are required to move a renewal to {new_status}.", 400, field='remarks')

        decision_date = values.get('decision_date') or today.isoformat()
        new_expiry = new_due = None
        previous_expiry, previous_due = approval['validity_expiry_date'], approval['renewal_due_date']
        if moving and new_status == 'Submitted':
            if not merged['authority_reference_number']:
                return _err("Enter the authority's reference number for the renewal application.", 400,
                            field='authority_reference_number')
            merged['submission_date'] = merged['submission_date'] or today.isoformat()
            if conn.execute("SELECT COUNT(*) FROM documents WHERE renewal_id = ?", (renewal_id,)).fetchone()[0] == 0:
                return _err('Attach at least one renewal document before submitting the renewal.', 409)
        if moving and new_status == 'Approved':
            new_expiry = values.get('new_validity_expiry_date') or renewal['new_validity_expiry_date']
            if not new_expiry:
                return _err('Enter the new validity expiry date granted by the authority.', 400,
                            field='new_validity_expiry_date')
            if new_expiry <= decision_date:
                return _err('The new validity expiry date must be after the decision date.', 400,
                            field='new_validity_expiry_date')
            old_expiry_date = parse_date(previous_expiry)
            if old_expiry_date and new_expiry <= old_expiry_date.isoformat():
                return _err(f'The new validity expiry date must be later than the current expiry ({previous_expiry}).',
                            400, field='new_validity_expiry_date')
            new_due = values.get('new_renewal_due_date') or renewal['new_renewal_due_date']
            if new_due:
                if new_due > new_expiry:
                    return _err('The next renewal due date cannot be after the new expiry date.', 400,
                                field='new_renewal_due_date')
            else:
                lead_value, lead_unit = lead_period_of(approval)
                new_due = recommended_renewal_due_date(new_expiry, lead_value, lead_unit)
                if not new_due:
                    new_due = (parse_date(new_expiry) - timedelta(days=DEFAULT_RENEWAL_LEAD_DAYS)).isoformat()

        # ---- write ----
        note = f"[{today.isoformat()} - {user['name']} ({user['role']})]: "
        note += f"{current} -> {new_status}." if moving else 'Details updated.'
        if remarks:
            note += f" {remarks}"
        history = ((renewal['remarks'] or '') + '\n' + note).strip()
        closing = moving and new_status in ('Approved', 'Rejected', 'Cancelled')

        conn.execute("""
            UPDATE renewals SET
                status = ?, remarks = ?,
                renewal_application_date = COALESCE(?, renewal_application_date),
                submission_date = ?, authority_reference_number = ?,
                new_validity_expiry_date = COALESCE(?, new_validity_expiry_date),
                new_renewal_due_date = COALESCE(?, new_renewal_due_date),
                fee_amount = COALESCE(?, fee_amount), challan_number = COALESCE(?, challan_number),
                decision_date = CASE WHEN ? THEN ? ELSE decision_date END,
                completed_at = CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE completed_at END,
                previous_validity_expiry_date = CASE WHEN ? THEN ? ELSE previous_validity_expiry_date END,
                previous_renewal_due_date = CASE WHEN ? THEN ? ELSE previous_renewal_due_date END,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (new_status, history, values.get('renewal_application_date'), merged['submission_date'],
              merged['authority_reference_number'], new_expiry or values.get('new_validity_expiry_date'),
              new_due or values.get('new_renewal_due_date'), fee, challan or None,
              1 if closing else 0, decision_date,
              1 if closing else 0,
              1 if (moving and new_status == 'Approved') else 0, previous_expiry,
              1 if (moving and new_status == 'Approved') else 0, previous_due,
              renewal_id))

        code = renewal['renewal_code']
        if not moving:
            log_activity(conn, approval, user['name'], user['role'], 'RENEWAL_UPDATED',
                         f"Renewal {code} details updated. {remarks}".strip())
            conn.commit()
            return jsonify({'success': True, 'message': 'Renewal details saved.', 'status': current})

        log_activity(conn, approval, user['name'], user['role'], 'RENEWAL_STATUS',
                     f"Renewal {code}: {current} -> {new_status}. {remarks}".strip(), current, new_status)
        title_kind = {'Submitted': 'INFO', 'Under Review': 'INFO', 'Clarification Required': 'URGENT',
                      'Approved': 'SUCCESS', 'Rejected': 'URGENT', 'Cancelled': 'INFO'}[new_status]
        text = {
            'Submitted': f"Renewal {code} was submitted to the authority (ref {merged['authority_reference_number']}).",
            'Under Review': f"Renewal {code} is under review by the authority.",
            'Clarification Required': f"The authority needs clarification on renewal {code}: {remarks}",
            'Approved': f"Renewal {code} was approved. New validity expiry: {new_expiry}.",
            'Rejected': f"Renewal {code} was rejected: {remarks}",
            'Cancelled': f"Renewal {code} was cancelled: {remarks}",
        }[new_status]
        _notify(conn, approval, f"RENEWAL {new_status.upper()}: {approval['approval_code']}", text, title_kind, today)

        if new_status == 'Approved':
            _install_renewed_validity(conn, approval, renewal, new_expiry, new_due, user, today, merged)
        else:
            recalculate_priority(conn, approval['id'], today)
        conn.commit()
        return jsonify({'success': True, 'status': new_status, 'message': f"Renewal {code} is now {new_status}."})
    finally:
        conn.close()


def _install_renewed_validity(conn, approval, renewal, new_expiry, new_due, user, today, merged):
    """The authority approved the renewal: the approval gets the new validity dates (and comes
    back to Approved if it had Expired). The replaced dates stay on the renewal row, the
    original documents are untouched, and the new expiry is recorded as a regulatory date."""
    old_expiry, old_due, old_status = approval['validity_expiry_date'], approval['renewal_due_date'], approval['current_status']
    status_note = ''
    new_remarks = approval['remarks'] or ''
    if old_status == 'Expired':
        status_note = " The approval returns from Expired to Approved."
        new_remarks = (new_remarks + f"\n[{today.isoformat()} - {user['name']} ({user['role']})]: "
                       f"Status changed from Expired to Approved. Remarks: Renewal {renewal['renewal_code']} approved.").strip()
    conn.execute("""
        UPDATE approvals SET validity_expiry_date = ?, renewal_due_date = ?, renewal_required = 1,
               current_status = 'Approved', remarks = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?
    """, (new_expiry, new_due, new_remarks, approval['id']))
    log_activity(conn, approval, user['name'], user['role'], 'RENEWAL_APPROVED',
                 f"Renewal {renewal['renewal_code']} approved. Validity expiry {old_expiry or 'not set'} -> {new_expiry}; "
                 f"renewal due {old_due or 'not set'} -> {new_due}.{status_note}", old_expiry, new_expiry)
    if old_status == 'Expired':
        log_activity(conn, approval, user['name'], user['role'], 'STATUS_CHANGE',
                     f"Workflow status changed from 'Expired' to 'Approved' by renewal {renewal['renewal_code']}.",
                     'Expired', 'Approved')
    conn.execute("""
        INSERT INTO verified_deadlines (approval_id, statutory_act_reference, entered_by, entered_date,
                                        verified_deadline_date, regulatory_notes, date_type, previous_date, entered_by_id)
        VALUES (?, ?, ?, ?, ?, ?, 'validity_expiry_date', ?, ?)
    """, (approval['id'], f"Renewal {renewal['renewal_code']} approved by the authority"
          + (f" (ref {merged['authority_reference_number']})" if merged.get('authority_reference_number') else ''),
          user['name'], today.isoformat(), new_expiry,
          f"Granted by renewal cycle {renewal['cycle_number']}. Next renewal due {new_due}.", old_expiry, user['id']))
    recalculate_priority(conn, approval['id'], today)
