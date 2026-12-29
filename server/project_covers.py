"""
Project directory cover images — upload + curated seed photos for known My Home projects.

Stored as basenames under CSCD_UPLOAD_FOLDER (same safety rules as document files).
Seed sources prefer Wikimedia Commons (CC BY-SA) photos of the real projects when available.
"""
from __future__ import annotations

import os
import re
import urllib.error
import urllib.request
from typing import Any, Mapping, Optional

from database import get_upload_folder

COVER_COLUMN = {'cover_image': 'TEXT'}

# Basename → public Wikimedia / Unsplash URL (width-capped). Matched by project name substring.
COVER_SEED_URLS: tuple[tuple[str, str], ...] = (
    (
        'avatar',
        'https://commons.wikimedia.org/wiki/Special:FilePath/'
        'My_Home_Avatar_from_Narasinghi_flyover_(1).jpg?width=1600',
    ),
    (
        'bhooja',
        'https://commons.wikimedia.org/wiki/Special:FilePath/'
        'Perspective_view_of_My_Home_Bhooja.jpg?width=1600',
    ),
    (
        'krishe',
        'https://commons.wikimedia.org/wiki/Special:FilePath/'
        'Financial_District,_Hyderabad_-_Wide_panoramic_skyline_view_from_Nanakramguda_to_Gachibowli.jpg'
        '?width=1600',
    ),
    (
        'ankura',
        # Villa / low-rise community stand-in (Unsplash — free use with attribution).
        'https://images.unsplash.com/photo-1600596542815-ffad4c1539a9?auto=format&fit=crop&w=1600&q=80',
    ),
    (
        'tridasa',
        'https://images.unsplash.com/photo-1600585154340-be6161a56a0c?auto=format&fit=crop&w=1600&q=80',
    ),
    (
        'mangala',
        'https://images.unsplash.com/photo-1545324418-cc1a3fa10c00?auto=format&fit=crop&w=1600&q=80',
    ),
)

_SAFE_NAME_RE = re.compile(r'[^A-Za-z0-9._-]+')


def ensure_project_cover_schema(conn) -> None:
    from database import _add_missing_columns
    _add_missing_columns(conn.cursor(), 'projects', COVER_COLUMN)


def cover_stored_path(stored_name: Optional[str]) -> Optional[str]:
    if not stored_name or stored_name in ('.', '..') or os.path.basename(stored_name) != stored_name:
        return None
    try:
        root = os.path.normcase(os.path.realpath(get_upload_folder()))
    except Exception:
        return None
    path = os.path.realpath(os.path.join(root, stored_name))
    if os.path.normcase(os.path.dirname(path)) != root or not os.path.isfile(path):
        return None
    return path


def public_cover_fields(row: Mapping[str, Any]) -> dict[str, Any]:
    """API fields — never expose raw filesystem paths to the client."""
    stored = row.get('cover_image')
    available = cover_stored_path(stored) is not None
    pid = row.get('id')
    return {
        'cover_available': available,
        'cover_url': f'/api/projects/{pid}/cover' if available and pid else None,
    }


def _seed_key_for_name(name: str) -> Optional[str]:
    low = (name or '').lower()
    for key, _url in COVER_SEED_URLS:
        if key in low:
            return key
    return None


def _download(url: str, dest: str, timeout: int = 45) -> bool:
    req = urllib.request.Request(
        url,
        headers={
            'User-Agent': 'CSCD-ProjectCovers/1.0 (legal-approvals demo; cover seed)',
            'Accept': 'image/*,*/*',
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False
    if not data or len(data) < 500:
        return False
    # Basic magic-byte check for JPEG/PNG/WebP
    if not (data[:3] == b'\xff\xd8\xff' or data[:8] == b'\x89PNG\r\n\x1a\n' or data[:4] == b'RIFF'):
        return False
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + '.partial'
    try:
        with open(tmp, 'wb') as handle:
            handle.write(data)
        os.replace(tmp, dest)
    except OSError:
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False
    return True


def seed_project_covers(conn, *, force: bool = False) -> dict[str, Any]:
    """
    Attach cover photos for known My Home demo projects that lack one.
    Downloads into the upload folder; skips when cover already present (unless force).
    """
    ensure_project_cover_schema(conn)
    try:
        upload_root = get_upload_folder()
    except Exception as exc:
        return {'ok': False, 'error': str(exc), 'updated': 0}

    rows = conn.execute("SELECT id, code, name, cover_image FROM projects ORDER BY id").fetchall()
    updated = 0
    skipped = 0
    failed: list[str] = []

    for row in rows:
        item = dict(row)
        if item.get('cover_image') and cover_stored_path(item['cover_image']) and not force:
            skipped += 1
            continue
        key = _seed_key_for_name(item.get('name') or '')
        if not key:
            skipped += 1
            continue
        url = next(u for k, u in COVER_SEED_URLS if k == key)
        safe = _SAFE_NAME_RE.sub('_', (item.get('code') or f'p{item["id"]}').lower())
        stored = f'project-cover-{item["id"]}_{safe}_{key}.jpg'
        dest = os.path.join(upload_root, stored)
        if not _download(url, dest):
            failed.append(item.get('name') or stored)
            continue
        conn.execute(
            "UPDATE projects SET cover_image = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (stored, item['id']),
        )
        updated += 1

    if updated:
        conn.commit()
    return {'ok': True, 'updated': updated, 'skipped': skipped, 'failed': failed}
