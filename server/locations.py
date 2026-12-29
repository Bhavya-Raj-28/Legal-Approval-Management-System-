"""
Multi-location access for CSCD.

Projects belong to a location (`projects.location_id`, with free-text `location` kept for display).
Users are assigned one or more locations via `user_locations`.

Rules
  * Every user — Legal Manager included — sees projects, approvals, documents, deadlines, reports,
    notifications and chatbot answers only for the locations assigned to them. A user with no
    assignment sees nothing (fail closed) until a Legal Manager assigns a city.
  * Assigning a city hub (Hyderabad / Bangalore) grants every site in that city.
  * A Legal Manager holding more than one city may narrow the view to one city with the header
    toggle; the client sends it as the X-CSCD-City header and the server applies it.
  * A Legal Manager may only grant cities they hold themselves.
  * Existing databases: locations are back-filled from distinct project location strings, and
    Legal Managers that had no assignment (the old unrestricted mode) get both city hubs once.
"""
from __future__ import annotations

import re

MANAGER = 'Legal Manager'
CITY_HEADER = 'X-CSCD-City'
_ISOLATION_FLAG = 'location_isolation_v1'

# Operating cities the Legal Manager can toggle between. Granular project sites map into these.
CITY_HUBS = (
    ('HYDERABAD', 'Hyderabad'),
    ('BANGALORE', 'Bangalore'),
)
CITY_CODES = tuple(code for code, _ in CITY_HUBS)


def _slug(text):
    raw = re.sub(r'[^A-Za-z0-9]+', '_', (text or '').strip().upper()).strip('_')
    return (raw or 'LOC')[:40]


def _infer_city_group(name, code=None):
    blob = f"{name or ''} {code or ''}".lower()
    if any(tok in blob for tok in ('bangalore', 'bengaluru', 'blr')):
        return 'BANGALORE'
    return 'HYDERABAD'


def ensure_location_schema(conn):
    """Additive: create location tables, projects.location_id, city hubs, and back-fill."""
    conn.execute("""
    CREATE TABLE IF NOT EXISTS locations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """)
    conn.execute("""
    CREATE TABLE IF NOT EXISTS user_locations (
        user_id INTEGER NOT NULL,
        location_id INTEGER NOT NULL,
        PRIMARY KEY (user_id, location_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (location_id) REFERENCES locations(id) ON DELETE CASCADE
    );
    """)
    loc_cols = {r[1] for r in conn.execute("PRAGMA table_info(locations)")}
    if 'city_group' not in loc_cols:
        conn.execute("ALTER TABLE locations ADD COLUMN city_group TEXT")
    if 'is_hub' not in loc_cols:
        conn.execute("ALTER TABLE locations ADD COLUMN is_hub INTEGER NOT NULL DEFAULT 0")

    cols = {r[1] for r in conn.execute("PRAGMA table_info(projects)")}
    if 'location_id' not in cols:
        conn.execute("ALTER TABLE projects ADD COLUMN location_id INTEGER REFERENCES locations(id)")

    # Ensure Hyderabad / Bangalore hub rows exist for the Legal Manager city toggle.
    for code, name in CITY_HUBS:
        row = conn.execute("SELECT id FROM locations WHERE code = ?", (code,)).fetchone()
        if row:
            conn.execute(
                "UPDATE locations SET name = ?, city_group = ?, is_hub = 1, active = 1 WHERE id = ?",
                (name, code, row['id']))
        else:
            conn.execute(
                "INSERT INTO locations (code, name, active, city_group, is_hub) VALUES (?, ?, 1, ?, 1)",
                (code, name, code))

    # Back-fill catalog from free-text project locations.
    for row in conn.execute(
            "SELECT DISTINCT TRIM(location) AS name FROM projects "
            "WHERE location IS NOT NULL AND TRIM(location) != ''").fetchall():
        name = row['name']
        existing = conn.execute(
            "SELECT id FROM locations WHERE LOWER(TRIM(name)) = LOWER(?)", (name,)).fetchone()
        if existing:
            continue
        code = _slug(name)
        base, n = code, 2
        while conn.execute("SELECT 1 FROM locations WHERE code = ?", (code,)).fetchone():
            code = f"{base}_{n}"
            n += 1
        city = _infer_city_group(name, code)
        conn.execute(
            "INSERT INTO locations (code, name, active, city_group, is_hub) VALUES (?, ?, 1, ?, 0)",
            (code, name, city))

    # Classify only locations still missing city_group (do not overwrite explicit values).
    for row in conn.execute("SELECT id, code, name, city_group FROM locations").fetchall():
        if (row['city_group'] or '').strip():
            continue
        city = _infer_city_group(row['name'], row['code'])
        conn.execute("UPDATE locations SET city_group = ? WHERE id = ?", (city, row['id']))

    # Point projects at the matching location row.
    conn.execute("""
        UPDATE projects SET location_id = (
            SELECT l.id FROM locations l
            WHERE LOWER(TRIM(l.name)) = LOWER(TRIM(projects.location))
            LIMIT 1
        )
        WHERE location_id IS NULL AND location IS NOT NULL AND TRIM(location) != ''
    """)

    # Audit history outlives deleted projects / approvals; remember where they were so their
    # history stays visible only within that city.
    conn.execute("""
    CREATE TABLE IF NOT EXISTS deleted_record_locations (
        kind TEXT NOT NULL,
        record_id INTEGER NOT NULL,
        project_id INTEGER,
        location_id INTEGER,
        PRIMARY KEY (kind, record_id)
    );
    """)
    conn.execute("""
    CREATE TRIGGER IF NOT EXISTS trg_remember_project_location BEFORE DELETE ON projects
    BEGIN
        INSERT OR REPLACE INTO deleted_record_locations (kind, record_id, project_id, location_id)
        VALUES ('project', OLD.id, OLD.id, OLD.location_id);
    END;
    """)
    conn.execute("""
    CREATE TRIGGER IF NOT EXISTS trg_remember_approval_location BEFORE DELETE ON approvals
    BEGIN
        INSERT OR REPLACE INTO deleted_record_locations (kind, record_id, project_id, location_id)
        VALUES ('approval', OLD.id, OLD.project_id,
                (SELECT location_id FROM projects WHERE id = OLD.project_id));
    END;
    """)

    _migrate_to_isolation(conn)


def _migrate_to_isolation(conn):
    """One-time switch from 'Legal Manager sees everything' to explicit city assignments: managers
    with no assignment keep their old reach by getting both hubs. Nobody else is granted anything."""
    conn.execute("CREATE TABLE IF NOT EXISTS system_state (key TEXT PRIMARY KEY, value TEXT)")
    if conn.execute("SELECT 1 FROM system_state WHERE key = ?", (_ISOLATION_FLAG,)).fetchone():
        return
    hub_ids = [r['id'] for r in conn.execute(
        "SELECT id FROM locations WHERE COALESCE(is_hub, 0) = 1 AND active = 1").fetchall()]
    for user in conn.execute("SELECT id FROM users WHERE role = ?", (MANAGER,)).fetchall():
        if conn.execute("SELECT 1 FROM user_locations WHERE user_id = ? LIMIT 1", (user['id'],)).fetchone():
            continue
        for lid in hub_ids:
            conn.execute("INSERT OR IGNORE INTO user_locations (user_id, location_id) VALUES (?, ?)",
                         (user['id'], lid))
    conn.execute("INSERT OR REPLACE INTO system_state (key, value) VALUES (?, '1')", (_ISOLATION_FLAG,))


def hub_id(conn, city_code):
    row = conn.execute(
        "SELECT id FROM locations WHERE code = ? AND COALESCE(is_hub, 0) = 1", (city_code,)).fetchone()
    return row['id'] if row else None


def grant_cities(conn, user_id, city_codes):
    """Give a user the hub of each city (used by seed / dev accounts)."""
    ensure_location_schema(conn)
    for code in city_codes:
        lid = hub_id(conn, code)
        if lid:
            conn.execute("INSERT OR IGNORE INTO user_locations (user_id, location_id) VALUES (?, ?)",
                         (user_id, lid))


def list_locations(conn, *, active_only=True, hubs_only=False):
    sql = "SELECT id, code, name, active, city_group, COALESCE(is_hub, 0) AS is_hub FROM locations WHERE 1=1"
    if active_only:
        sql += " AND active = 1"
    if hubs_only:
        sql += " AND COALESCE(is_hub, 0) = 1"
    sql += " ORDER BY COALESCE(is_hub, 0) DESC, name COLLATE NOCASE"
    return [dict(r) for r in conn.execute(sql).fetchall()]


def list_city_hubs(conn):
    """Hyderabad / Bangalore hubs for the Legal Manager location toggle."""
    ensure_location_schema(conn)
    hubs = list_locations(conn, hubs_only=True)
    # Stable order matching CITY_HUBS.
    order = {code: i for i, (code, _) in enumerate(CITY_HUBS)}
    hubs.sort(key=lambda h: order.get(h['code'], 99))
    return hubs


def location_ids_for_city(conn, city_code):
    """All active location ids that belong to a city hub (including the hub itself)."""
    if city_code not in CITY_CODES:
        return []
    ensure_location_schema(conn)
    return [r['id'] for r in conn.execute(
        "SELECT id FROM locations WHERE active = 1 AND city_group = ?", (city_code,)).fetchall()]


def ensure_location_for_name(conn, name, city=None):
    """Return location id for a display name, creating the row (in `city`, else inferred) if needed.

    A new site is reachable only through its city hub; it is never granted to users one by one."""
    ensure_location_schema(conn)
    name = (name or '').strip()
    if not name:
        return None
    row = conn.execute(
        "SELECT id FROM locations WHERE LOWER(TRIM(name)) = LOWER(?)", (name,)).fetchone()
    if row:
        return row['id']
    code = _slug(name)
    base, n = code, 2
    while conn.execute("SELECT 1 FROM locations WHERE code = ?", (code,)).fetchone():
        code = f"{base}_{n}"
        n += 1
    city = city if city in CITY_CODES else _infer_city_group(name, code)
    cur = conn.execute(
        "INSERT INTO locations (code, name, active, city_group, is_hub) VALUES (?, ?, 1, ?, 0)",
        (code, name, city))
    return cur.lastrowid


def location_city(conn, location_id):
    if not location_id:
        return None
    row = conn.execute("SELECT city_group FROM locations WHERE id = ?", (location_id,)).fetchone()
    return row['city_group'] if row else None


def expand_hub_location_ids(conn, location_ids):
    """If a city hub is assigned, include every active site in that city."""
    if not location_ids:
        return frozenset()
    expanded = set(location_ids)
    placeholders = ','.join('?' * len(location_ids))
    hubs = conn.execute(
        f"SELECT city_group FROM locations WHERE id IN ({placeholders}) "
        f"AND COALESCE(is_hub, 0) = 1 AND city_group IS NOT NULL",
        list(location_ids)).fetchall()
    for hub in hubs:
        for lid in location_ids_for_city(conn, hub['city_group']):
            expanded.add(lid)
    return frozenset(expanded)


def set_project_location(conn, project_id, location_name, city=None):
    """Keep projects.location text and location_id in sync."""
    lid = ensure_location_for_name(conn, location_name, city)
    conn.execute("UPDATE projects SET location = ?, location_id = ? WHERE id = ?",
                 ((location_name or '').strip(), lid, project_id))
    return lid


def requested_city(user_id=None):
    """The city chosen in the header toggle for the current request (None = all of the user's cities).

    Only applies to the signed-in user's own scope, never to other users looked up in the request."""
    try:
        from flask import g, has_request_context, request
    except ImportError:  # pragma: no cover
        return None
    if not has_request_context():
        return None
    user = getattr(g, 'user', None)
    if not user or (user_id is not None and user['id'] != user_id):
        return None
    city = (request.headers.get(CITY_HEADER) or '').strip().upper()
    return city if city in CITY_CODES else None


def user_location_ids(conn, user_id, role=None, *, apply_city=True):
    """Frozenset of location ids the user may see (may be empty). Applies to every role.

    Assigning a city hub (Hyderabad / Bangalore) grants every site in that city. For the signed-in
    user, the header city toggle narrows the set further (apply_city=False ignores the toggle).
    """
    rows = conn.execute(
        "SELECT location_id FROM user_locations WHERE user_id = ?", (user_id,)).fetchall()
    allowed = expand_hub_location_ids(conn, frozenset(r['location_id'] for r in rows))
    city = requested_city(user_id) if apply_city else None
    if city:
        allowed = allowed & frozenset(location_ids_for_city(conn, city))
    return allowed


def user_city_codes(conn, user_id):
    """Cities the user holds at least one location in (ignores the header toggle)."""
    ids = user_location_ids(conn, user_id, apply_city=False)
    if not ids:
        return []
    placeholders = ','.join('?' * len(ids))
    rows = conn.execute(
        f"SELECT DISTINCT city_group FROM locations WHERE id IN ({placeholders}) AND city_group IS NOT NULL",
        list(ids)).fetchall()
    order = {code: i for i, code in enumerate(CITY_CODES)}
    return sorted({r['city_group'] for r in rows}, key=lambda c: order.get(c, 99))


def set_user_locations(conn, user_id, location_ids):
    """Replace a user's location assignments."""
    cleaned, seen = [], set()
    for raw in location_ids or []:
        try:
            lid = int(raw)
        except (TypeError, ValueError):
            continue
        if lid in seen:
            continue
        if conn.execute("SELECT 1 FROM locations WHERE id = ? AND active = 1", (lid,)).fetchone() is None:
            raise ValueError(f'Location {lid} is not an active location.')
        seen.add(lid)
        cleaned.append(lid)
    conn.execute("DELETE FROM user_locations WHERE user_id = ?", (user_id,))
    for lid in cleaned:
        conn.execute("INSERT INTO user_locations (user_id, location_id) VALUES (?, ?)", (user_id, lid))
    return cleaned


def project_location_id(conn, project_id):
    if not project_id:
        return None
    row = conn.execute("SELECT location_id FROM projects WHERE id = ?", (project_id,)).fetchone()
    return row['location_id'] if row else None


def user_may_receive_for_project(conn, user_id, role, project_id, *, apply_city=False):
    """True when the project is in one of the user's locations (every role). Notices without a
    project (account / summary) are not location-scoped."""
    if not project_id:
        return True
    loc = project_location_id(conn, project_id)
    if loc is None:
        # A project with no location belongs to no city: nobody location-bound may see it.
        return False
    return loc in user_location_ids(conn, user_id, role, apply_city=apply_city)


def approval_project_id(conn, approval_id):
    row = conn.execute("SELECT project_id FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    return row['project_id'] if row else None


def approval_location_clause(conn, user_id, role, alias='a'):
    """AND-clause + params limiting approvals (alias) to projects in the user's locations."""
    allowed = user_location_ids(conn, user_id, role)
    if not allowed:
        return ' AND 1=0', []
    placeholders = ','.join('?' * len(allowed))
    return (f" AND EXISTS (SELECT 1 FROM projects _lp WHERE _lp.id = {alias}.project_id "
            f"AND _lp.location_id IN ({placeholders}))", list(allowed))


def filter_recipient_ids(conn, recipient_ids, project_id, users_by_id=None, always_include=None):
    """Drop recipients who may not receive alerts for this project: every role, managers and
    assignees included, must hold the project's location. `always_include` is accepted for
    compatibility but grants nothing — a stale cross-city assignment must not leak the record."""
    if not recipient_ids:
        return []
    kept = []
    for uid in sorted(set(recipient_ids)):
        role = None
        if users_by_id and uid in users_by_id:
            role = users_by_id[uid].get('role')
        else:
            row = conn.execute("SELECT role FROM users WHERE id = ?", (uid,)).fetchone()
            role = row['role'] if row else None
        if role and user_may_receive_for_project(conn, uid, role, project_id):
            kept.append(uid)
    return kept


def projects_location_clause(conn, user_id, role, alias='p'):
    """SQL AND-clause + params so only projects in the user's locations are returned."""
    allowed = user_location_ids(conn, user_id, role)
    if not allowed:
        return ' AND 1=0', []
    placeholders = ','.join('?' * len(allowed))
    return f' AND {alias}.location_id IN ({placeholders})', list(allowed)


def attach_user_locations(conn, user_dict):
    """Add location_ids / locations / city_groups onto a user dict."""
    ensure_location_schema(conn)
    uid = user_dict['id']
    role = user_dict.get('role')
    ids = list(user_location_ids(conn, uid, role, apply_city=False))
    user_dict['location_ids'] = ids
    user_dict['location_unrestricted'] = False
    if ids:
        placeholders = ','.join('?' * len(ids))
        rows = conn.execute(
            f"SELECT id, code, name, active, city_group, COALESCE(is_hub, 0) AS is_hub "
            f"FROM locations WHERE id IN ({placeholders}) ORDER BY name COLLATE NOCASE",
            ids).fetchall()
        user_dict['locations'] = [dict(r) for r in rows]
    else:
        user_dict['locations'] = []
    user_dict['city_groups'] = user_city_codes(conn, uid)
    # There is no city switcher: everyone works in the location(s) saved on their account.
    user_dict['can_toggle_location'] = False
    return user_dict


def locations_outside_actor(conn, actor_id, location_ids):
    """Ids in `location_ids` that the actor does not hold (ignores the header toggle)."""
    held = user_location_ids(conn, actor_id, apply_city=False)
    out = []
    for raw in location_ids or []:
        try:
            lid = int(raw)
        except (TypeError, ValueError):
            continue
        # Granting a hub grants the whole city, so the actor must hold every site in it.
        expanded = expand_hub_location_ids(conn, [lid]) or frozenset([lid])
        if not expanded <= held:
            out.append(lid)
    return out


def assign_locations_as(conn, actor_id, target_id, requested_ids):
    """Replace `target_id`'s locations on behalf of `actor_id`. The actor may only grant locations
    they hold; assignments the target has outside the actor's reach are kept. Raises
    PermissionError for an out-of-reach grant and ValueError for an unknown location."""
    outside = locations_outside_actor(conn, actor_id, requested_ids)
    if outside:
        raise PermissionError('You can only assign cities that you are assigned to yourself.')
    return set_user_locations(conn, target_id, merge_assignment(conn, actor_id, target_id, requested_ids))


def merge_assignment(conn, actor_id, target_id, requested_ids):
    """New assignment for `target_id` when edited by `actor_id`: the requested ids (all within the
    actor's reach) plus whatever the target already holds outside the actor's reach."""
    held = user_location_ids(conn, actor_id, apply_city=False)
    current = [r['location_id'] for r in conn.execute(
        "SELECT location_id FROM user_locations WHERE user_id = ?", (target_id,)).fetchall()]
    keep = [lid for lid in current
            if not (expand_hub_location_ids(conn, [lid]) or frozenset([lid])) <= held]
    return list(dict.fromkeys([*requested_ids, *keep]))
