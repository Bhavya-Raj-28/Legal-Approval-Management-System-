"""
Audit history: who did what, to what, and when.

Everything that matters ends up in the append-only `audit_events` table (see
database.ensure_audit_schema):

* approval, project and document changes already written to `activity_logs` are copied by a
  database trigger, so no existing write path can be missed;
* sign-in and security events, user and role management, exports, document downloads,
  deletions and notification runs are written by `record()` below, inside the same transaction
  as the change they describe.

The acting user always comes from the session, never from the request. Passwords, password
hashes, tokens and temporary passwords are never written to the audit history.

Who may read it: a Legal Manager sees the complete history (including sign-in and
user-management events). Legal Executives have no access to the audit page (they see an
approval's own timeline in the approval drawer).
"""
import re
from datetime import datetime, timezone

from flask import Blueprint, Response, g, has_request_context, jsonify, request

from database import get_db_connection
from reporting import csv_response_text, fmt_stamp

audit_bp = Blueprint('audit', __name__)

CATEGORIES = {
    'AUTH': 'Sign-in & security',
    'USER': 'Users & roles',
    'APPROVAL': 'Approvals & workflow',
    'DOCUMENT': 'Documents',
    'PROJECT': 'Projects',
    'REPORT': 'Reports & exports',
    'SYSTEM': 'System & notifications',
}
# Kept for documentation / older tests; Legal Managers now see every category.
MANAGER_SCOPED_OUT_CATEGORIES = ()

MAX_SUMMARY = 2000
MAX_VALUE = 500
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
EXPORT_LIMIT = 20000
_DATE = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')


def _now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def _clip(value, limit):
    if value is None:
        return None
    text = str(value)
    return text if len(text) <= limit else text[:limit - 3] + '...'


def _actor(actor):
    """(user id, name, role) of whoever is acting: the explicit actor, else the signed-in user,
    else the system itself (scheduler, command line)."""
    if actor is None and has_request_context() and g.get('user'):
        actor = g.user
    if actor is None:
        return None, 'System', 'Automated'
    return actor.get('id'), actor.get('name') or 'System', actor.get('role') or 'Automated'


def record(conn, action_type, summary, category, *, entity_type=None, entity_id=None, entity_label=None,
           approval=None, project_id=None, project_name=None, old_value=None, new_value=None, actor=None):
    """Append one event to the audit history, using the caller's connection (so it commits or
    rolls back together with the change it describes). `approval` is an approvals row (or any
    mapping with id, approval_code and project_id)."""
    if category not in CATEGORIES:
        raise ValueError(f'Unknown audit category {category!r}')
    actor_id, actor_name, actor_role = _actor(actor)
    approval_id = approval_code = None
    if approval is not None:
        approval_id = approval['id']
        approval_code = approval['approval_code']
        if project_id is None:
            project_id = approval['project_id']
    if project_id is not None and project_name is None:
        row = conn.execute("SELECT name FROM projects WHERE id = ?", (project_id,)).fetchone()
        project_name = row['name'] if row else None
    if entity_type is None and approval is not None:
        entity_type, entity_id, entity_label = 'approval', approval_id, approval_code
    ip = request.remote_addr if has_request_context() else None
    conn.execute("""
        INSERT INTO audit_events (occurred_at, actor_user_id, actor_name, actor_role, action_type, category,
                                  entity_type, entity_id, entity_label, approval_id, project_id,
                                  approval_code, project_name, summary, old_value, new_value, ip_address, source)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'app')
    """, (_now(), actor_id, actor_name, actor_role, action_type, category, entity_type, entity_id,
          _clip(entity_label, 200), approval_id, project_id, approval_code, _clip(project_name, 200),
          _clip(summary, MAX_SUMMARY) or '', _clip(old_value, MAX_VALUE), _clip(new_value, MAX_VALUE), ip))


def allowed_categories(role):
    if role == 'Legal Manager':
        return tuple(CATEGORIES)
    return ()


# ----------------------------------------------------------------------------
# Reading the history
# ----------------------------------------------------------------------------
def _int_arg(name, default=None, minimum=1, maximum=None):
    raw = request.args.get(name)
    if raw in (None, ''):
        return default, None
    try:
        value = int(raw)
    except ValueError:
        return None, f"'{name}' must be a whole number."
    if value < minimum or (maximum is not None and value > maximum):
        return None, f"'{name}' is out of range."
    return value, None


def _filters():
    """(sql WHERE clause, parameters, error) for the audit query string and the signed-in role."""
    categories = allowed_categories(g.user['role'])
    where = [f"category IN ({','.join('?' * len(categories))})"]
    params = list(categories)

    category = request.args.get('category', '').strip().upper()
    if category:
        if category not in CATEGORIES:
            return None, None, f"Unknown category '{category}'."
        if category not in categories:
            return None, None, "You cannot view that category of the audit history."
        where.append("category = ?")
        params.append(category)

    action = request.args.get('action', '').strip().upper()
    if action:
        where.append("action_type = ?")
        params.append(action)

    for arg, column in (('actor_id', 'actor_user_id'), ('approval_id', 'approval_id'), ('project_id', 'project_id')):
        value, error = _int_arg(arg)
        if error:
            return None, None, error
        if value is not None:
            where.append(f"{column} = ?")
            params.append(value)

    for arg, op in (('from', '>='), ('to', '<=')):
        text = request.args.get(arg, '').strip()
        if text:
            if not _DATE.match(text):
                return None, None, f"'{arg}' must be a date (YYYY-MM-DD)."
            where.append(f"date(occurred_at) {op} ?")
            params.append(text)

    query = request.args.get('q', '').strip()
    if query:
        like = '%' + query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        where.append("(summary LIKE ? ESCAPE '\\' OR actor_name LIKE ? ESCAPE '\\' OR entity_label LIKE ? ESCAPE '\\' "
                     "OR approval_code LIKE ? ESCAPE '\\' OR project_name LIKE ? ESCAPE '\\')")
        params.extend([like] * 5)

    # Location: events about a project / approval only for the user's locations / city.
    from locations import ensure_location_schema, user_location_ids
    conn = get_db_connection()
    try:
        ensure_location_schema(conn)
        allowed = sorted(user_location_ids(conn, g.user['id'], g.user['role']))
    finally:
        conn.close()
    event_project = ("COALESCE(audit_events.project_id, "
                     "(SELECT project_id FROM approvals WHERE id = audit_events.approval_id), "
                     "(SELECT project_id FROM deleted_record_locations "
                     " WHERE kind = 'approval' AND record_id = audit_events.approval_id))")
    event_location = (f"COALESCE((SELECT location_id FROM projects WHERE id = {event_project}), "
                      f"(SELECT location_id FROM deleted_record_locations "
                      f" WHERE kind = 'project' AND record_id = {event_project}), "
                      f"(SELECT location_id FROM deleted_record_locations "
                      f" WHERE kind = 'approval' AND record_id = audit_events.approval_id))")
    if allowed:
        where.append(f"({event_project} IS NULL OR {event_location} IN ({','.join('?' * len(allowed))}))")
        params.extend(allowed)
    else:
        where.append(f"{event_project} IS NULL")
    return ' AND '.join(where), params, None


_COLUMNS = ("id, occurred_at, actor_user_id, actor_name, actor_role, action_type, category, entity_type, "
            "entity_id, entity_label, approval_id, project_id, approval_code, project_name, summary, "
            "old_value, new_value, ip_address")


@audit_bp.route('/api/audit', methods=['GET'])
def list_audit():
    where, params, error = _filters()
    if error:
        return jsonify({'error': error}), 400
    page, error = _int_arg('page', 1)
    if error:
        return jsonify({'error': error}), 400
    page_size, error = _int_arg('page_size', DEFAULT_PAGE_SIZE, maximum=MAX_PAGE_SIZE)
    if error:
        return jsonify({'error': error}), 400

    categories = allowed_categories(g.user['role'])
    in_scope = f"category IN ({','.join('?' * len(categories))})"
    conn = get_db_connection()
    try:
        total = conn.execute(f"SELECT COUNT(*) FROM audit_events WHERE {where}", params).fetchone()[0]
        pages = max(1, -(-total // page_size))
        page = min(page, pages)
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM audit_events WHERE {where} ORDER BY occurred_at DESC, id DESC LIMIT ? OFFSET ?",
            params + [page_size, (page - 1) * page_size]).fetchall()
        actions = [r[0] for r in conn.execute(
            f"SELECT DISTINCT action_type FROM audit_events WHERE {in_scope} ORDER BY action_type", categories)]
        actors = [{'id': r['actor_user_id'], 'name': r['actor_name']} for r in conn.execute(
            f"SELECT DISTINCT actor_user_id, actor_name FROM audit_events WHERE {in_scope} "
            "ORDER BY actor_name COLLATE NOCASE LIMIT 300", categories)]
    finally:
        conn.close()
    return jsonify({
        'events': [dict(r) for r in rows],
        'total': total, 'page': page, 'page_size': page_size, 'pages': pages,
        'facets': {
            'categories': [{'id': c, 'label': CATEGORIES[c]} for c in categories],
            'actions': actions, 'actors': actors,
        },
    })


@audit_bp.route('/api/audit/export', methods=['GET'])
def export_audit():
    """The filtered audit history as CSV (at most EXPORT_LIMIT rows, newest first). The export
    is itself recorded in the audit history."""
    where, params, error = _filters()
    if error:
        return jsonify({'error': error}), 400
    conn = get_db_connection()
    try:
        total = conn.execute(f"SELECT COUNT(*) FROM audit_events WHERE {where}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM audit_events WHERE {where} ORDER BY occurred_at DESC, id DESC LIMIT ?",
            params + [EXPORT_LIMIT]).fetchall()
        exported = len(rows)
        record(conn, 'AUDIT_EXPORTED',
               f"Exported {exported} audit event(s) to CSV" + (f" (limited from {total})." if total > exported else "."),
               'REPORT', entity_type='report', entity_label='Audit history')
        conn.commit()
    finally:
        conn.close()
    header = ['Event ID', 'Time', 'Actor', 'Role', 'Category', 'Action', 'Entity', 'Approval', 'Project',
              'Summary', 'Previous value', 'New value', 'IP address']
    body = csv_response_text(header, (
        [r['id'], fmt_stamp(r['occurred_at']), r['actor_name'], r['actor_role'], CATEGORIES.get(r['category'], r['category']),
         r['action_type'], r['entity_label'], r['approval_code'], r['project_name'], r['summary'],
         r['old_value'], r['new_value'], r['ip_address']] for r in rows))
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    return Response(body, mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment;filename=Audit_History_{stamp}.csv'})
