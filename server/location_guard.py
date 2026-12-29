"""
Request-level location isolation.

Runs after the authentication gate on every /api/ request. Any route that addresses a single
record (project, approval, document, renewal, expedite request or user) and any request body that
names a project_id / approval_id is refused unless that record belongs to a location the signed-in
user is assigned to. List endpoints apply the same scope in their SQL (locations.*_clause).

Record access follows the user's assigned cities, not the header city toggle: a Legal Manager who
holds both cities can still open a Hyderabad approval while the dashboard shows Bangalore.
"""
from flask import g, request

from auth import forbidden
from database import get_db_connection
from locations import (
    approval_project_id, ensure_location_schema, user_location_ids, user_may_receive_for_project,
)

OUT_OF_SCOPE = 'This record belongs to a location you are not assigned to.'

# view_arg name -> SQL returning the project id for that record.
_RECORD_PROJECT_SQL = {
    'project_id': "SELECT id FROM projects WHERE id = ?",
    'approval_id': "SELECT project_id FROM approvals WHERE id = ?",
    'doc_id': ("SELECT COALESCE(d.project_id, a.project_id) FROM documents d "
               "LEFT JOIN approvals a ON a.id = d.approval_id WHERE d.id = ?"),
    'renewal_id': ("SELECT a.project_id FROM renewals r JOIN approvals a ON a.id = r.approval_id "
                   "WHERE r.id = ?"),
    'request_id': ("SELECT a.project_id FROM expedite_requests e JOIN approvals a ON a.id = e.approval_id "
                   "WHERE e.id = ?"),
    'checklist_item_id': ("SELECT a.project_id FROM approval_checklist_items c "
                          "JOIN approvals a ON a.id = c.approval_id WHERE c.id = ?"),
}


def _project_for(conn, key, value):
    row = conn.execute(_RECORD_PROJECT_SQL[key], (value,)).fetchone()
    return row[0] if row else None


def _body_ids():
    """project_id / approval_id named in a JSON or form body."""
    data = request.get_json(silent=True) if request.is_json else None
    source = data if isinstance(data, dict) else request.form
    out = {}
    for key in ('project_id', 'approval_id'):
        raw = source.get(key) if source else None
        if raw in (None, ''):
            continue
        try:
            out[key] = int(raw)
        except (TypeError, ValueError):
            continue
    return out


def _may_see_project(conn, project_id):
    return user_may_receive_for_project(conn, g.user['id'], g.user['role'], project_id)


def _may_manage_user(conn, target_id):
    """A user record is reachable when it is the caller, has no city yet, or shares a city."""
    if target_id == g.user['id']:
        return True
    target = user_location_ids(conn, target_id, apply_city=False)
    if not target:
        return True
    return bool(target & user_location_ids(conn, g.user['id'], apply_city=False))


def enforce_location_scope():
    if not request.path.startswith('/api/') or getattr(g, 'user', None) is None:
        return None
    if request.endpoint is None or request.endpoint.startswith('auth.'):
        return None
    view_args = request.view_args or {}
    body = _body_ids() if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') else {}
    if not view_args and not body:
        return None

    conn = get_db_connection()
    try:
        ensure_location_schema(conn)
        for key in _RECORD_PROJECT_SQL:
            if key not in view_args:
                continue
            project_id = _project_for(conn, key, view_args[key])
            if project_id is None:
                continue   # the route answers 404 itself
            if not _may_see_project(conn, project_id):
                return forbidden(OUT_OF_SCOPE)
        if 'user_id' in view_args and not _may_manage_user(conn, view_args['user_id']):
            return forbidden('That user works in a location you are not assigned to.')
        if 'project_id' in body:
            project_id = _project_for(conn, 'project_id', body['project_id'])
            if project_id is not None and not _may_see_project(conn, project_id):
                return forbidden(OUT_OF_SCOPE)
        if 'approval_id' in body:
            project_id = approval_project_id(conn, body['approval_id'])
            if project_id is not None and not _may_see_project(conn, project_id):
                return forbidden(OUT_OF_SCOPE)
    finally:
        conn.close()
    return None


def init_location_guard(app):
    app.before_request(enforce_location_scope)
