"""
Multiple people may be assigned to one approval.

`approvals.assigned_to_id` / `assigned_to_name` stay as the primary (first) assignee for
older screens and reports. The `approval_assignees` table is the full list used for
permissions, "My Assigned", and validity-expiry emails.
"""
from auth import CASE_WORKERS


def ensure_assignee_schema(conn):
    conn.execute("""
    CREATE TABLE IF NOT EXISTS approval_assignees (
        approval_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        assigned_at TEXT DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (approval_id, user_id),
        FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    """)
    # Back-fill from the single assigned_to_id column (idempotent).
    conn.execute("""
        INSERT OR IGNORE INTO approval_assignees (approval_id, user_id, assigned_at)
        SELECT id, assigned_to_id, COALESCE(updated_at, created_at, CURRENT_TIMESTAMP)
        FROM approvals
        WHERE assigned_to_id IS NOT NULL
    """)


def list_assignees(conn, approval_id):
    rows = conn.execute("""
        SELECT u.id, u.name, u.email, u.role, u.avatar, u.active
        FROM approval_assignees aa
        JOIN users u ON u.id = aa.user_id
        WHERE aa.approval_id = ?
        ORDER BY u.name COLLATE NOCASE
    """, (approval_id,)).fetchall()
    return [dict(r) for r in rows]


def assignee_ids_for(conn, approval_id):
    return [r['id'] for r in list_assignees(conn, approval_id)]


def approvals_for_user_sql(alias='a'):
    """SQL fragment: true when the user is among the approval's assignees (or legacy column)."""
    return (
        f"({alias}.assigned_to_id = ? OR EXISTS ("
        f"SELECT 1 FROM approval_assignees aa WHERE aa.approval_id = {alias}.id AND aa.user_id = ?))"
    )


def set_assignees(conn, approval_id, user_ids, assigned_by_name=None):
    """Replace the assignee list. Returns (primary_user_row_or_None, all_assignee_rows)."""
    cleaned = []
    seen = set()
    for raw in user_ids or []:
        try:
            uid = int(raw)
        except (TypeError, ValueError):
            continue
        if uid in seen:
            continue
        seen.add(uid)
        cleaned.append(uid)

    from locations import approval_project_id, ensure_location_schema, user_may_receive_for_project
    ensure_location_schema(conn)
    project_id = approval_project_id(conn, approval_id)
    people = []
    for uid in cleaned:
        row = conn.execute(
            "SELECT id, name, email, role, active FROM users WHERE id = ?", (uid,)).fetchone()
        if row is None:
            raise ValueError(f'User {uid} was not found.')
        if int(row['active'] or 0) != 1:
            raise ValueError(f"{row['name']} is deactivated and cannot be assigned work.")
        if row['role'] not in CASE_WORKERS:
            raise ValueError(f"{row['name']} cannot be assigned (role {row['role']}).")
        if project_id and not user_may_receive_for_project(conn, uid, row['role'], project_id):
            raise ValueError(f"{row['name']} is not assigned to this project's location and cannot work on it.")
        people.append(dict(row))

    conn.execute("DELETE FROM approval_assignees WHERE approval_id = ?", (approval_id,))
    for person in people:
        conn.execute(
            "INSERT INTO approval_assignees (approval_id, user_id) VALUES (?, ?)",
            (approval_id, person['id']))

    primary = people[0] if people else None
    conn.execute(
        "UPDATE approvals SET assigned_to_id = ?, assigned_to_name = ?, assigned_by_name = COALESCE(?, assigned_by_name), "
        "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (primary['id'] if primary else None,
         primary['name'] if primary else None,
         assigned_by_name,
         approval_id))
    return primary, people


def attach_assignees(conn, approval_dict):
    """Add assignees / assigned_to_ids onto an approval dict (mutates and returns it)."""
    people = list_assignees(conn, approval_dict['id'])
    approval_dict['assignees'] = people
    approval_dict['assigned_to_ids'] = [p['id'] for p in people]
    if people and not approval_dict.get('assigned_to_name'):
        approval_dict['assigned_to_name'] = ', '.join(p['name'] for p in people)
    elif people and len(people) > 1:
        approval_dict['assigned_to_name'] = ', '.join(p['name'] for p in people)
    return approval_dict


def user_is_assignee(conn, approval_id, user_id):
    if user_id is None:
        return False
    row = conn.execute(
        "SELECT 1 FROM approval_assignees WHERE approval_id = ? AND user_id = ?",
        (approval_id, user_id)).fetchone()
    if row:
        return True
    legacy = conn.execute(
        "SELECT 1 FROM approvals WHERE id = ? AND assigned_to_id = ?",
        (approval_id, user_id)).fetchone()
    return legacy is not None
