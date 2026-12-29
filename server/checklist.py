"""
Required-document checklist for each approval.

Each approval keeps its own list of document names the authority needs. Every item is Pending or
Uploaded and may point at one of the approval's uploaded documents. Deleting the approval removes
its checklist; deleting a linked document sets that item back to Pending.

Who may do what (also in auth.ACCESS_RULES): everyone signed in can read; a Legal Manager can
change any checklist, a Legal Executive only on approvals assigned to them. Every change is written
to the approval's activity timeline.
"""
from flask import Blueprint, g, jsonify, request

from auth import deny_unless_assignee
from database import get_db_connection
from workflow import log_activity

checklist_bp = Blueprint('checklist', __name__)

CHECKLIST_STATUSES = ('Pending', 'Uploaded')
MAX_NAME_LENGTH = 150
MAX_ITEMS = 100


def ensure_checklist_schema(conn):
    conn.execute("""
    CREATE TABLE IF NOT EXISTS approval_checklist_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        approval_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending', 'Uploaded')),
        document_id INTEGER,
        sort_order INTEGER NOT NULL DEFAULT 0,
        created_by_name TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_by_name TEXT,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE CASCADE,
        FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE SET NULL
    );
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_checklist_approval ON approval_checklist_items(approval_id)")
    conn.execute("""
    CREATE TRIGGER IF NOT EXISTS trg_checklist_document_removed
    BEFORE DELETE ON documents
    BEGIN
        UPDATE approval_checklist_items
           SET status = 'Pending', document_id = NULL, updated_at = CURRENT_TIMESTAMP
         WHERE document_id = OLD.id;
    END;
    """)


def checklist_for(conn, approval_id):
    ensure_checklist_schema(conn)
    rows = conn.execute("""
        SELECT c.*, d.document_code, d.title AS document_title
        FROM approval_checklist_items c
        LEFT JOIN documents d ON d.id = c.document_id
        WHERE c.approval_id = ?
        ORDER BY c.sort_order, c.id
    """, (approval_id,)).fetchall()
    return [dict(r) for r in rows]


def checklist_summary(items):
    total = len(items)
    uploaded = sum(1 for i in items if i['status'] == 'Uploaded')
    return {
        'total': total,
        'uploaded': uploaded,
        'pending': total - uploaded,
        'percent': (uploaded * 200 + total) // (2 * total) if total else 0,   # half rounds up, as in the client
        'complete': total > 0 and uploaded == total,
    }


def checklist_payload(conn, approval):
    items = checklist_for(conn, approval['id'])
    return {
        'approval_id': approval['id'],
        'items': items,
        'summary': checklist_summary(items),
        'can_edit': deny_unless_assignee(approval) is None,
    }


def _err(message, status, **extra):
    return jsonify({'error': message, **extra}), status


def _clean_name(raw):
    return ' '.join(str(raw or '').split())[:MAX_NAME_LENGTH]


def _name_taken(conn, approval_id, name, exclude_id=None):
    row = conn.execute(
        "SELECT 1 FROM approval_checklist_items WHERE approval_id = ? AND lower(name) = lower(?) AND id != ?",
        (approval_id, name, exclude_id or 0)).fetchone()
    return row is not None


def _document_of_approval(conn, approval_id, raw):
    """(document row, error) for an optional document_id that must belong to this approval."""
    if raw in (None, ''):
        return None, None
    try:
        doc_id = int(raw)
    except (TypeError, ValueError):
        return None, _err('Choose one of this approval\'s documents.', 400, field='document_id')
    doc = conn.execute("SELECT id, document_code, title FROM documents WHERE id = ? AND approval_id = ?",
                       (doc_id, approval_id)).fetchone()
    if doc is None:
        return None, _err('That document is not attached to this approval.', 400, field='document_id')
    return doc, None


def _who():
    return g.user['name'], g.user['role']


@checklist_bp.route('/api/approvals/<int:approval_id>/checklist', methods=['GET', 'POST'])
def approval_checklist(approval_id):
    conn = get_db_connection()
    try:
        ensure_checklist_schema(conn)
        approval = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        if approval is None:
            return _err('Approval record not found', 404)
        if request.method == 'GET':
            return jsonify(checklist_payload(conn, approval))

        denied = deny_unless_assignee(approval)
        if denied:
            return denied
        data = request.get_json(silent=True) or {}
        name = _clean_name(data.get('name'))
        if len(name) < 2:
            return _err('Enter the document name.', 400, field='name')
        if _name_taken(conn, approval_id, name):
            return _err(f'"{name}" is already on this checklist.', 409, field='name')
        count = conn.execute("SELECT COUNT(*) FROM approval_checklist_items WHERE approval_id = ?",
                             (approval_id,)).fetchone()[0]
        if count >= MAX_ITEMS:
            return _err(f'A checklist can hold at most {MAX_ITEMS} documents.', 400)
        doc, error = _document_of_approval(conn, approval_id, data.get('document_id'))
        if error:
            return error
        status = data.get('status') or ('Uploaded' if doc else 'Pending')
        if status not in CHECKLIST_STATUSES:
            return _err('Status must be Pending or Uploaded.', 400, field='status')
        user_name, user_role = _who()
        conn.execute("""
            INSERT INTO approval_checklist_items
                (approval_id, name, status, document_id, sort_order, created_by_name, updated_by_name)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (approval_id, name, status, doc['id'] if doc else None, count + 1, user_name, user_name))
        log_activity(conn, approval, user_name, user_role, 'CHECKLIST_ITEM_ADDED',
                     f'Added "{name}" to the required documents checklist ({status}).', None, status)
        conn.commit()
        return jsonify({**checklist_payload(conn, approval), 'message': f'"{name}" added to the checklist.'}), 201
    finally:
        conn.close()


@checklist_bp.route('/api/checklist/<int:checklist_item_id>', methods=['PATCH', 'DELETE'])
def checklist_item(checklist_item_id):
    conn = get_db_connection()
    try:
        ensure_checklist_schema(conn)
        item = conn.execute("SELECT * FROM approval_checklist_items WHERE id = ?", (checklist_item_id,)).fetchone()
        if item is None:
            return _err('Checklist item not found', 404)
        approval = conn.execute("SELECT * FROM approvals WHERE id = ?", (item['approval_id'],)).fetchone()
        denied = deny_unless_assignee(approval)
        if denied:
            return denied
        user_name, user_role = _who()

        if request.method == 'DELETE':
            conn.execute("DELETE FROM approval_checklist_items WHERE id = ?", (checklist_item_id,))
            log_activity(conn, approval, user_name, user_role, 'CHECKLIST_ITEM_REMOVED',
                         f'Removed "{item["name"]}" from the required documents checklist.', item['status'], None)
            conn.commit()
            return jsonify({**checklist_payload(conn, approval), 'message': f'"{item["name"]}" removed.'})

        data = request.get_json(silent=True) or {}
        name, status, document_id = item['name'], item['status'], item['document_id']
        changes = []
        if 'name' in data:
            new_name = _clean_name(data.get('name'))
            if len(new_name) < 2:
                return _err('Enter the document name.', 400, field='name')
            if new_name != name:
                if _name_taken(conn, approval['id'], new_name, exclude_id=checklist_item_id):
                    return _err(f'"{new_name}" is already on this checklist.', 409, field='name')
                changes.append(f'renamed "{name}" to "{new_name}"')
                name = new_name
        if 'document_id' in data:
            doc, error = _document_of_approval(conn, approval['id'], data.get('document_id'))
            if error:
                return error
            new_doc_id = doc['id'] if doc else None
            if new_doc_id != document_id:
                changes.append(f"linked {doc['document_code']}" if doc else 'unlinked its file')
                document_id = new_doc_id
                if doc and 'status' not in data:
                    data['status'] = 'Uploaded'
        if 'status' in data:
            new_status = data.get('status')
            if new_status not in CHECKLIST_STATUSES:
                return _err('Status must be Pending or Uploaded.', 400, field='status')
            if new_status != status:
                changes.append(f'marked {new_status}')
                status = new_status
            if status == 'Pending' and document_id and 'document_id' not in data:
                document_id = None
        if not changes:
            return jsonify({**checklist_payload(conn, approval), 'message': 'Nothing changed.'})
        conn.execute("""
            UPDATE approval_checklist_items
               SET name = ?, status = ?, document_id = ?, updated_by_name = ?, updated_at = CURRENT_TIMESTAMP
             WHERE id = ?
        """, (name, status, document_id, user_name, checklist_item_id))
        log_activity(conn, approval, user_name, user_role, 'CHECKLIST_ITEM_UPDATED',
                     f'Checklist "{name}": ' + ', '.join(changes) + '.', item['status'], status)
        conn.commit()
        return jsonify({**checklist_payload(conn, approval), 'message': f'"{name}" updated.'})
    finally:
        conn.close()
