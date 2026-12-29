"""
Canonical statutory approvals and issuing authorities for CSCD.

Only these seven approval types (and their authorities) are offered in the create form
and used for validity-expiry email reminders. Spelling is normalised to the official names.
"""

# (approval_type label, authority code, authority short display name)
CANONICAL_APPROVALS = (
    ('NOC for Height Clearance', 'AAI', 'Airports Authority of India'),
    ('Irrigation Approval', 'IRRIGATION', 'Govt of Telangana Irrigation & CAD Department'),
    ('SEIAA Approval', 'SEIAA', 'SEIAA'),
    ('Fire NOC', 'FIRE', 'State Disaster Response & Fire Services Dept'),
    ('Building Permit', 'HMDA', 'HMDA - Planning Dept'),
    ('RERA Registration', 'TG_RERA', 'Real Estate Regulatory Authority'),
    ('Consent for Establishment (Expansion)', 'TSPCB', 'Telangana State Pollution Control'),
)

CANONICAL_APPROVAL_TYPES = tuple(row[0] for row in CANONICAL_APPROVALS)
CANONICAL_AUTHORITY_CODES = tuple(dict.fromkeys(row[1] for row in CANONICAL_APPROVALS))

# Custom approvals (anything outside the seven) link to this placeholder authority row; the
# real issuing body typed by the user lives in approvals.authority_name.
CUSTOM_AUTHORITY_CODE = 'CUSTOM'
CUSTOM_AUTHORITY_DEFAULT_NAME = 'Other authority'
CUSTOM_APPROVAL_TYPE_MAX = 150
CUSTOM_AUTHORITY_NAME_MAX = 150

# Display label for approval rows: custom approvals show the authority the user entered.
AUTHORITY_LABEL_SQL = (
    "CASE WHEN auth.code = 'CUSTOM' "
    "THEN COALESCE(NULLIF(a.authority_name, ''), auth.short_name) "
    "ELSE auth.short_name END"
)

# Seed / reference rows for the seven authorities (id is assigned by seed when replacing).
AUTHORITY_SEED = (
    # code, name, short_name, description, jurisdiction, portal, email, phone, address, logo
    ('AAI', 'Airports Authority of India', 'Airports Authority of India',
     'Issues NOC for height clearance around aerodromes through the NOCAS system.',
     'Hyderabad Airport Funnel Zone', 'AAI NOCAS', 'nocas.hyd@aai.aero', '040-24008123',
     'RGIA, Shamshabad, Hyderabad', 'aai.png'),
    ('IRRIGATION', 'Govt of Telangana Irrigation & CAD Department', 'Govt of Telangana Irrigation & CAD Department',
     'Irrigation clearances for projects affecting canals, tanks and command areas.',
     'State of Telangana', 'Irrigation Department Portal', 'irrigation@telangana.gov.in', '040-23220333',
     'Irrigation & CAD Department, Errum Manzil, Hyderabad', 'irrigation.png'),
    ('SEIAA', 'SEIAA', 'SEIAA',
     'SEIAA environmental clearances under the EIA Notification.',
     'State of Telangana', 'PARIVESH / SEIAA', 'seiaa-ts@gov.in', '040-23232222',
     'SEIAA Telangana, Hyderabad', 'seiaa.png'),
    ('FIRE', 'State Disaster Response & Fire Services Dept', 'State Disaster Response & Fire Services Dept',
     'Provisional and final Fire NOCs for buildings and occupancies.',
     'State of Telangana', 'TS Fire NOC System', 'dg.fire@telangana.gov.in', '040-23442944',
     'State Fire Headquarters, Mint Compound, Hyderabad', 'fire.png'),
    ('HMDA', 'HMDA - Planning Dept', 'HMDA - Planning Dept',
     'Building permits, layout and master-plan sanctions in the HMDA area.',
     'Hyderabad Metropolitan Region', 'TS-bPASS / HMDA', 'planning@hmda.gov.in', '040-27003311',
     'Swarna Jayanti Complex, SR Nagar, Hyderabad', 'hmda.png'),
    ('TG_RERA', 'Real Estate Regulatory Authority', 'Real Estate Regulatory Authority',
     'Project registration and compliance under the RERA Act, 2016.',
     'State of Telangana', 'TSRERA Online Portal', 'secretary-rera@telangana.gov.in', '040-27632424',
     'RTC Cross Roads, Chikkadpally, Hyderabad', 'rera.png'),
    ('TSPCB', 'Telangana State Pollution Control', 'Telangana State Pollution Control',
     'Consent for Establishment (CFE / Expansion) and related environmental consents.',
     'State of Telangana', 'TSPCB Online', 'membersecy-tspcb@telangana.gov.in', '040-23887500',
     'TSPCB, Sanathnagar, Hyderabad', 'tspcb.png'),
)


# Legacy labels kept readable / matchable after renames.
_LEGACY_APPROVAL_ALIASES = {
    'moef approval': 'SEIAA Approval',
}


def is_canonical_approval(approval_type, authority_code=None):
    """True when the approval type (and optional authority code) is one of the seven."""
    if not approval_type:
        return False
    raw = approval_type.strip().lower()
    needle = _LEGACY_APPROVAL_ALIASES.get(raw, raw).lower()
    for label, code, _ in CANONICAL_APPROVALS:
        if label.lower() == needle:
            if authority_code is None or authority_code == code:
                return True
    return False


def rename_legacy_approval_types(conn):
    """Rewrite stored approval_type values that used old MoEF naming."""
    cur = conn.execute(
        "UPDATE approvals SET approval_type = 'SEIAA Approval' WHERE lower(approval_type) = 'moef approval'"
    )
    return cur.rowcount


def authority_logo_url(code):
    """Public URL for the authority mark, or None."""
    for row in AUTHORITY_SEED:
        if row[0] == code:
            return f'/static/img/authorities/{row[9]}'
    return None


def ensure_catalog_authorities(conn):
    """Upsert the seven canonical authorities by code. Does not delete extras (see retire)."""
    for code, name, short_name, description, jurisdiction, portal, email, phone, address, _logo in AUTHORITY_SEED:
        exists = conn.execute("SELECT id FROM authorities WHERE code = ?", (code,)).fetchone()
        if exists:
            conn.execute("""
                UPDATE authorities
                   SET name = ?, short_name = ?, description = ?, jurisdiction = ?,
                       portal_name = ?, contact_email = ?, contact_phone = ?, address = ?
                 WHERE code = ?
            """, (name, short_name, description, jurisdiction, portal, email, phone, address, code))
            continue
        conn.execute("""
            INSERT INTO authorities (code, name, short_name, description, jurisdiction, portal_name,
                                    contact_email, contact_phone, address)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (code, name, short_name, description, jurisdiction, portal, email, phone, address))


def ensure_custom_authority(conn):
    """Return the id of the placeholder authority used by custom approvals, creating it on the
    first custom approval. It is never listed by /api/authorities."""
    row = conn.execute(
        "SELECT id FROM authorities WHERE code = ?", (CUSTOM_AUTHORITY_CODE,)
    ).fetchone()
    if row:
        return row[0]
    cur = conn.execute("""
        INSERT INTO authorities (code, name, short_name, description, jurisdiction, portal_name,
                                contact_email, contact_phone, address)
        VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, NULL)
    """, (
        CUSTOM_AUTHORITY_CODE,
        'Other / Custom Authority',
        CUSTOM_AUTHORITY_DEFAULT_NAME,
        'Placeholder for custom approvals; the issuing body is stored on each approval.',
        'As entered on the approval',
    ))
    return cur.lastrowid


def _infer_canonical_code(authority_name=None, approval_type=None):
    """Best-effort canonical code from free-text authority / approval labels."""
    blob = f"{authority_name or ''} {approval_type or ''}".strip().lower()
    if not blob:
        return None
    if 'tspcb' in blob or 'pollution control' in blob or 'consent for establishment' in blob or 'consent for operation' in blob:
        return 'TSPCB'
    if 'airport' in blob or blob.startswith('aai') or ' nocas' in f' {blob}' or 'height clearance' in blob or 'height re-validation' in blob:
        return 'AAI'
    if 'irrigation' in blob or 'cad department' in blob:
        return 'IRRIGATION'
    if 'seiaa' in blob or 'moef' in blob or 'environmental clearance' in blob:
        return 'SEIAA'
    if 'fire' in blob:
        return 'FIRE'
    if 'hmda' in blob or 'metropolitan development' in blob or 'layout' in blob or 'building permit' in blob:
        return 'HMDA'
    if 'rera' in blob:
        return 'TG_RERA'
    return None


def repair_authority_mappings(conn):
    """Re-link approvals/documents that name a canonical authority but point at the wrong row.

    Never deletes approvals or authorities. Syncs denormalized ``authority_name`` to the
    canonical short_name so filters and the authority directory stay consistent (e.g. TSPCB).
    """
    rows = conn.execute(
        "SELECT id, code, short_name FROM authorities WHERE code IN ({})".format(
            ','.join('?' * len(CANONICAL_AUTHORITY_CODES))
        ),
        CANONICAL_AUTHORITY_CODES,
    ).fetchall()
    by_code = {r['code']: r for r in rows}
    remapped_approvals = 0
    synced_names = 0
    remapped_docs = 0

    for a in conn.execute(
        "SELECT id, authority_id, authority_name, approval_type FROM approvals"
    ).fetchall():
        current = conn.execute(
            "SELECT code, short_name FROM authorities WHERE id = ?", (a['authority_id'],)
        ).fetchone()
        # Custom approvals keep the authority name the user typed.
        if current is not None and current['code'] == CUSTOM_AUTHORITY_CODE:
            continue
        # Prefer the denormalized authority_name; fall back to approval_type only when the
        # linked row is missing or non-canonical (avoids remapping valid historical types).
        name_code = _infer_canonical_code(a['authority_name'])
        type_code = _infer_canonical_code(approval_type=a['approval_type'])
        if current is None or current['code'] not in CANONICAL_AUTHORITY_CODES:
            inferred = name_code or type_code
            target = by_code.get(inferred) if inferred else None
            if target and a['authority_id'] != target['id']:
                conn.execute(
                    "UPDATE approvals SET authority_id = ?, authority_name = ? WHERE id = ?",
                    (target['id'], target['short_name'], a['id']),
                )
                remapped_approvals += 1
                continue
        elif name_code and name_code != current['code'] and name_code in by_code:
            target = by_code[name_code]
            conn.execute(
                "UPDATE approvals SET authority_id = ?, authority_name = ? WHERE id = ?",
                (target['id'], target['short_name'], a['id']),
            )
            remapped_approvals += 1
            continue
        if current and current['code'] in CANONICAL_AUTHORITY_CODES:
            if (a['authority_name'] or '') != current['short_name']:
                conn.execute(
                    "UPDATE approvals SET authority_name = ? WHERE id = ?",
                    (current['short_name'], a['id']),
                )
                synced_names += 1

    for d in conn.execute("""
        SELECT d.id, d.authority_name FROM documents d
        LEFT JOIN approvals a ON a.id = d.approval_id
        LEFT JOIN authorities auth ON auth.id = a.authority_id
        WHERE d.authority_name IS NOT NULL AND d.authority_name != ''
          AND COALESCE(auth.code, '') != ?
    """, (CUSTOM_AUTHORITY_CODE,)).fetchall():
        inferred = _infer_canonical_code(d['authority_name'])
        if not inferred or inferred not in by_code:
            continue
        short = by_code[inferred]['short_name']
        if d['authority_name'] != short:
            conn.execute(
                "UPDATE documents SET authority_name = ? WHERE id = ?",
                (short, d['id']),
            )
            remapped_docs += 1

    return {
        'remapped_approvals': remapped_approvals,
        'synced_authority_names': synced_names,
        'synced_document_names': remapped_docs,
    }


def retire_non_canonical_authorities(conn):
    """Remove authorities that are not in the canonical seven, when nothing references them.

    Approvals (and anything joined through approval_id) keep their foreign keys: if any
    approval still points at a legacy authority row, that row is left in place so history
    stays readable. Dropdowns / filters only offer canonical rows via the API.
    """
    rows = conn.execute("SELECT id, code FROM authorities").fetchall()
    removed = []
    retained = []
    for row in rows:
        code = row['code'] if hasattr(row, 'keys') else row[1]
        auth_id = row['id'] if hasattr(row, 'keys') else row[0]
        if code in CANONICAL_AUTHORITY_CODES or code == CUSTOM_AUTHORITY_CODE:
            continue
        refs = conn.execute(
            "SELECT COUNT(*) FROM approvals WHERE authority_id = ?", (auth_id,)
        ).fetchone()[0]
        if refs:
            retained.append({'id': auth_id, 'code': code, 'approvals': refs})
            continue
        conn.execute("DELETE FROM authorities WHERE id = ?", (auth_id,))
        removed.append({'id': auth_id, 'code': code})
    return {'removed': removed, 'retained_with_history': retained}


def is_canonical_authority_code(code):
    return bool(code) and code in CANONICAL_AUTHORITY_CODES
