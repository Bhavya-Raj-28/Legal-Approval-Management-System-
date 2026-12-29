"""
Read-only chatbot data API.

Returns approval (and related) information for the signed-in user only. Legal Managers see
org-wide authorised records; Legal Executives see approvals on projects in their permitted
locations (same browse visibility as the Approvals / project screens — not limited to
assignee). Mutations elsewhere still require assignment.

The chatbot never receives a database connection or raw SQL. Callers use these HTTP endpoints
under the normal session / CSRF / ACCESS_RULES gate.
"""
from flask import Blueprint, g, jsonify, request

from auth import EXECUTIVE, is_privileged
from database import get_db_connection
from locations import ensure_location_schema, user_location_ids
from workflow import lead_period_of, preparation_should_begin, recommended_renewal_due_date
from notifications import app_today

chatbot_bp = Blueprint('chatbot', __name__)

MAX_LIST = 50
SAFE_APPROVAL_FIELDS = (
    'id', 'approval_code', 'approval_type', 'current_status', 'priority',
    'authority_name', 'authority_short_name', 'authority_code',
    'reference_number', 'project_id', 'project_name', 'project_code',
    'location_name', 'location_id',
    'assigned_to_id', 'assigned_to_name',
    'submission_date', 'official_deadline', 'validity_expiry_date',
    'renewal_required', 'renewal_due_date',
    'authority_lead_period', 'authority_lead_unit',
    'fee_amount', 'challan_number', 'remarks',
    'created_at', 'updated_at',
)


def _scope_clause(conn, user_id, role, alias='a'):
    """(AND-clause, params) limiting every role to their locations / city.

    Location-only (not assignee ∩ location) so status questions like "expired approvals"
    match what users already see on project / Approvals screens.
    """
    ensure_location_schema(conn)
    allowed = user_location_ids(conn, user_id, role)
    if not allowed:
        return ' AND 1=0', []
    placeholders = ','.join('?' * len(allowed))
    loc = (f" AND EXISTS (SELECT 1 FROM projects _p WHERE _p.id = {alias}.project_id "
           f"AND _p.location_id IN ({placeholders}))")
    return loc, list(allowed)


def _approval_in_scope(conn, approval_id, user_id, role):
    """True when this approval is visible to the signed-in user under chatbot rules."""
    scope_sql, scope_params = _scope_clause(conn, user_id, role, alias='a')
    row = conn.execute(
        f"SELECT a.id FROM approvals a WHERE a.id = ?{scope_sql}",
        (approval_id, *scope_params),
    ).fetchone()
    return row is not None


def _public_approval(row, today=None):
    """Whitelist fields safe for chatbot consumption (no internal auth / filesystem data)."""
    today = today or app_today()
    data = {key: row[key] for key in SAFE_APPROVAL_FIELDS if key in row.keys()}
    lead_value, lead_unit = lead_period_of(row)
    data['authority_lead_period'] = lead_value if lead_value is not None else data.get('authority_lead_period')
    data['authority_lead_unit'] = lead_unit
    data['recommended_renewal_due_date'] = recommended_renewal_due_date(
        data.get('validity_expiry_date'), lead_value, lead_unit)
    data['preparation_should_begin'] = preparation_should_begin(row, today)
    return data


def _base_select():
    return """
        SELECT a.id, a.approval_code, a.approval_type, a.current_status, a.priority,
               a.authority_name, CASE WHEN auth.code = 'CUSTOM' THEN COALESCE(NULLIF(a.authority_name, ''), auth.short_name) ELSE auth.short_name END AS authority_short_name, auth.code AS authority_code,
               a.reference_number, a.project_id, p.name AS project_name, p.code AS project_code,
               p.location AS location_name, p.location_id,
               a.assigned_to_id, a.assigned_to_name,
               a.submission_date, a.official_deadline, a.validity_expiry_date,
               a.renewal_required, a.renewal_due_date,
               a.authority_lead_period, a.authority_lead_unit,
               a.fee_amount, a.challan_number, a.remarks,
               a.created_at, a.updated_at
        FROM approvals a
        JOIN projects p ON p.id = a.project_id
        JOIN authorities auth ON auth.id = a.authority_id
        WHERE 1=1
    """


@chatbot_bp.route('/api/chatbot/approvals', methods=['GET'])
def list_chatbot_approvals():
    """List approvals visible to the signed-in user (read-only, scoped)."""
    conn = get_db_connection()
    try:
        user_id, role = g.user['id'], g.user['role']
        scope_sql, scope_params = _scope_clause(conn, user_id, role, alias='a')
        params = list(scope_params)
        sql = _base_select() + scope_sql

        status = (request.args.get('status') or '').strip()
        if status:
            sql += " AND a.current_status = ?"
            params.append(status)

        project_id = request.args.get('project_id')
        if project_id:
            try:
                sql += " AND a.project_id = ?"
                params.append(int(project_id))
            except (TypeError, ValueError):
                return jsonify({'error': 'project_id must be an integer.'}), 400

        search = (request.args.get('search') or request.args.get('q') or '').strip()
        if search:
            like = f"%{search}%"
            sql += """ AND (
                a.approval_code LIKE ? OR a.approval_type LIKE ? OR a.authority_name LIKE ?
                OR a.reference_number LIKE ? OR p.name LIKE ? OR p.code LIKE ?
            )"""
            params.extend([like, like, like, like, like, like])

        try:
            limit = min(max(int(request.args.get('limit', MAX_LIST)), 1), MAX_LIST)
        except (TypeError, ValueError):
            limit = MAX_LIST

        sql += " ORDER BY a.id DESC LIMIT ?"
        params.append(limit)

        rows = conn.execute(sql, params).fetchall()
        today = app_today()
        items = [_public_approval(row, today) for row in rows]
        return jsonify({
            'approvals': items,
            'count': len(items),
            'limit': limit,
            'scope': 'organisation' if is_privileged() else 'location',
            'read_only': True,
        })
    finally:
        conn.close()


@chatbot_bp.route('/api/chatbot/approvals/<int:approval_id>', methods=['GET'])
def chatbot_approval_detail(approval_id):
    """One approval in scope, plus a compact renewals summary. Out-of-scope → 404."""
    conn = get_db_connection()
    try:
        user_id, role = g.user['id'], g.user['role']
        if not _approval_in_scope(conn, approval_id, user_id, role):
            return jsonify({'error': 'Approval not found'}), 404

        row = conn.execute(_base_select() + " AND a.id = ?", (approval_id,)).fetchone()
        if row is None:
            return jsonify({'error': 'Approval not found'}), 404

        today = app_today()
        payload = _public_approval(row, today)
        renewals = conn.execute("""
            SELECT id, renewal_code, cycle_number, status,
                   renewal_application_date, submission_date,
                   previous_validity_expiry_date, previous_renewal_due_date,
                   new_validity_expiry_date, new_renewal_due_date,
                   decision_date, created_at, completed_at
            FROM renewals WHERE approval_id = ? ORDER BY id DESC
        """, (approval_id,)).fetchall()
        payload['renewals'] = [dict(r) for r in renewals]
        payload['read_only'] = True
        return jsonify(payload)
    finally:
        conn.close()


@chatbot_bp.route('/api/chatbot/context', methods=['GET'])
def chatbot_context():
    """Compact scoped snapshot for chatbot grounding (counts + recent / due items)."""
    conn = get_db_connection()
    try:
        user_id, role = g.user['id'], g.user['role']
        scope_sql, scope_params = _scope_clause(conn, user_id, role, alias='a')
        today = app_today()

        total = conn.execute(
            f"SELECT COUNT(*) FROM approvals a WHERE 1=1{scope_sql}", scope_params
        ).fetchone()[0]
        open_count = conn.execute(
            f"""SELECT COUNT(*) FROM approvals a
                WHERE a.current_status NOT IN ('Approved', 'Rejected', 'Expired'){scope_sql}""",
            scope_params,
        ).fetchone()[0]
        renewal_tracked = conn.execute(
            f"""SELECT COUNT(*) FROM approvals a
                WHERE a.renewal_required = 1
                  AND a.current_status IN ('Approved', 'Expired'){scope_sql}""",
            scope_params,
        ).fetchone()[0]

        recent = conn.execute(
            _base_select() + scope_sql + " ORDER BY a.updated_at DESC, a.id DESC LIMIT 10",
            scope_params,
        ).fetchall()

        return jsonify({
            'read_only': True,
            'scope': 'organisation' if is_privileged() else 'location',
            'user': {
                'id': user_id,
                'name': g.user['name'],
                'role': role,
            },
            'summary': {
                'total_approvals': total,
                'open_approvals': open_count,
                'renewal_tracked': renewal_tracked,
                'as_of_date': today.isoformat(),
            },
            'recent_approvals': [_public_approval(r, today) for r in recent],
        })
    finally:
        conn.close()


@chatbot_bp.route('/api/chatbot/ask', methods=['POST'])
def chatbot_ask():
    """Grounded Q&A: retrieve scoped CSCD records, then answer via vLLM (Gemma).

    Body: { "question": "...", "history": [...], "stream": true|false }.
    When stream is true, responds with NDJSON lines:
      {"type":"meta","streaming":true}
      {"type":"token","text":"..."}
      {"type":"done", ...full result fields...}
      {"type":"error","error":"...","status":400|503}
    Never accepts raw SQL or unconstrained data dumps.
    """
    import json
    import queue
    import threading

    from flask import Response, stream_with_context

    from chatbot_rag import answer_question

    data = request.get_json(silent=True) or {}
    question = data.get('question') if isinstance(data, dict) else None
    if not isinstance(question, str) or not question.strip():
        return jsonify({'error': 'Question is required.'}), 400

    history = []
    raw_hist = data.get('history') if isinstance(data, dict) else None
    if isinstance(raw_hist, list):
        for turn in raw_hist[-12:]:
            if not isinstance(turn, dict):
                continue
            role = turn.get('role')
            text = turn.get('text') or turn.get('content')
            if role in ('user', 'assistant') and isinstance(text, str) and text.strip():
                history.append({'role': role, 'text': text.strip()[:2000]})

    want_stream = bool(isinstance(data, dict) and data.get('stream'))
    user = dict(g.user)

    if not want_stream:
        conn = get_db_connection()
        try:
            try:
                result = answer_question(conn, user, question, history=history)
            except ValueError as exc:
                return jsonify({'error': str(exc)}), 400
            except RuntimeError as exc:
                return jsonify({'error': str(exc)}), 503
            return jsonify(result)
        finally:
            conn.close()

    token_q: queue.Queue = queue.Queue()
    outcome: dict = {}

    def worker():
        conn = get_db_connection()
        try:
            def on_token(piece: str):
                if piece:
                    token_q.put(('token', piece))

            try:
                outcome['result'] = answer_question(
                    conn, user, question, history=history, on_token=on_token)
            except ValueError as exc:
                outcome['error'] = ('error', str(exc), 400)
            except RuntimeError as exc:
                outcome['error'] = ('error', str(exc), 503)
            except Exception as exc:  # noqa: BLE001 — surface to the client stream
                outcome['error'] = ('error', str(exc) or 'Assistant failed.', 503)
        finally:
            conn.close()
            token_q.put(('end', None))

    def generate():
        yield json.dumps({'type': 'meta', 'streaming': True}, ensure_ascii=False) + '\n'
        threading.Thread(target=worker, daemon=True).start()
        saw_token = False
        while True:
            kind, payload = token_q.get()
            if kind == 'end':
                break
            saw_token = True
            yield json.dumps({'type': 'token', 'text': payload}, ensure_ascii=False) + '\n'
        err = outcome.get('error')
        if err:
            yield json.dumps(
                {'type': 'error', 'error': err[1], 'status': err[2]},
                ensure_ascii=False,
            ) + '\n'
            return
        result = outcome.get('result') or {}
        # Deterministic / help paths never call on_token — push the full answer once.
        if not saw_token and (result.get('answer') or result.get('headline')):
            yield json.dumps(
                {'type': 'token', 'text': result.get('answer') or result.get('headline') or ''},
                ensure_ascii=False,
            ) + '\n'
        done = {'type': 'done', **result}
        yield json.dumps(done, ensure_ascii=False) + '\n'

    return Response(
        stream_with_context(generate()),
        mimetype='application/x-ndjson',
        headers={
            'Cache-Control': 'no-cache, no-transform',
            'X-Accel-Buffering': 'no',
        },
    )
