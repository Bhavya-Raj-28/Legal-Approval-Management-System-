"""
Remove approvals tied to authorities outside the seven canonical Telangana set.

Safety:
  * Operates ONLY on the LocalAppData development database.
  * Refuses the original project-root / OneDrive legal_approvals.db.
  * Copies a timestamped backup beside the development database before any write.
  * Preserves projects, users, canonical authorities, and their approvals.

Deletes, for each non-canonical approval: renewals, notifications (and read/dismiss/
unread rows), documents, activity logs, verified deadlines, expedite requests,
reviews, email dispatches, assignees, then the approval itself. Unreferenced
legacy authority rows are retired afterwards.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
from datetime import datetime

from catalog import CANONICAL_AUTHORITY_CODES, retire_non_canonical_authorities
from database import (
    _is_inside,
    development_data_dir,
    development_db_path,
    protected_database_reason,
)


DEPENDENT_TABLES = (
    ('renewals', 'approval_id'),
    ('notifications', 'approval_id'),
    ('documents', 'approval_id'),
    ('activity_logs', 'approval_id'),
    ('verified_deadlines', 'approval_id'),
    ('expedite_requests', 'approval_id'),
    ('approval_reviews', 'approval_id'),
    ('email_dispatches', 'approval_id'),
    ('approval_assignees', 'approval_id'),
)

NOTIFICATION_CHILD_TABLES = (
    'notification_reads',
    'notification_dismissals',
    'notification_unreads',
)


def _assert_dev_only(path: str) -> str:
    target = os.path.abspath(path)
    reason = protected_database_reason(target)
    if reason:
        raise SystemExit(f'Refusing cleanup: {reason}')
    if not _is_inside(target, development_data_dir()):
        raise SystemExit(
            'Refusing cleanup: target must be inside the development-data directory '
            f'({development_data_dir()}). Got: {target}'
        )
    if not os.path.isfile(target):
        raise SystemExit(f'Refusing cleanup: development database not found at {target}')
    return target


def _backup(path: str) -> str:
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    backup = f'{path}.pre-noncanonical-cleanup-{stamp}.bak'
    shutil.copy2(path, backup)
    return backup


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def _count_in(conn: sqlite3.Connection, table: str, column: str, ids: list[int]) -> int:
    if not ids or not _table_exists(conn, table):
        return 0
    placeholders = ','.join('?' * len(ids))
    return conn.execute(
        f'SELECT COUNT(*) FROM {table} WHERE {column} IN ({placeholders})', ids
    ).fetchone()[0]


def _delete_in(conn: sqlite3.Connection, table: str, column: str, ids: list[int]) -> int:
    if not ids or not _table_exists(conn, table):
        return 0
    placeholders = ','.join('?' * len(ids))
    cur = conn.execute(
        f'DELETE FROM {table} WHERE {column} IN ({placeholders})', ids
    )
    return cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0


def cleanup(db_path: str | None = None) -> dict:
    target = _assert_dev_only(db_path or development_db_path())
    backup_path = _backup(target)

    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')

    placeholders = ','.join('?' * len(CANONICAL_AUTHORITY_CODES))
    approval_rows = conn.execute(
        f"""
        SELECT a.id, a.approval_code, auth.code AS authority_code, auth.short_name
          FROM approvals a
          JOIN authorities auth ON auth.id = a.authority_id
         WHERE auth.code NOT IN ({placeholders})
         ORDER BY a.id
        """,
        CANONICAL_AUTHORITY_CODES,
    ).fetchall()
    approval_ids = [int(r['id']) for r in approval_rows]

    planned = {
        'approvals': len(approval_ids),
        'renewals': _count_in(conn, 'renewals', 'approval_id', approval_ids),
        'notifications': _count_in(conn, 'notifications', 'approval_id', approval_ids),
        'documents': _count_in(conn, 'documents', 'approval_id', approval_ids),
        'activity_logs': _count_in(conn, 'activity_logs', 'approval_id', approval_ids),
        'verified_deadlines': _count_in(conn, 'verified_deadlines', 'approval_id', approval_ids),
        'expedite_requests': _count_in(conn, 'expedite_requests', 'approval_id', approval_ids),
        'approval_reviews': _count_in(conn, 'approval_reviews', 'approval_id', approval_ids),
        'email_dispatches': _count_in(conn, 'email_dispatches', 'approval_id', approval_ids),
        'approval_assignees': _count_in(conn, 'approval_assignees', 'approval_id', approval_ids),
    }

    notification_ids = []
    if approval_ids and _table_exists(conn, 'notifications'):
        nph = ','.join('?' * len(approval_ids))
        notification_ids = [
            int(r[0]) for r in conn.execute(
                f'SELECT id FROM notifications WHERE approval_id IN ({nph})', approval_ids
            ).fetchall()
        ]
    for child in NOTIFICATION_CHILD_TABLES:
        planned[child] = _count_in(conn, child, 'notification_id', notification_ids)

    deleted = {k: 0 for k in planned}
    deleted['legacy_authorities_removed'] = 0

    try:
        # Children of notifications first (FK), then dependents, then approvals.
        for child in NOTIFICATION_CHILD_TABLES:
            deleted[child] = _delete_in(conn, child, 'notification_id', notification_ids)

        for table, column in DEPENDENT_TABLES:
            deleted[table] = _delete_in(conn, table, column, approval_ids)

        if approval_ids:
            aph = ','.join('?' * len(approval_ids))
            cur = conn.execute(
                f'DELETE FROM approvals WHERE id IN ({aph})', approval_ids
            )
            deleted['approvals'] = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0

        retire = retire_non_canonical_authorities(conn)
        deleted['legacy_authorities_removed'] = len(retire.get('removed') or [])
        deleted['legacy_authorities_retained_with_history'] = len(
            retire.get('retained_with_history') or []
        )

        # Sanity: no non-canonical approvals remain
        leftover = conn.execute(
            f"""
            SELECT COUNT(*) FROM approvals a
            JOIN authorities auth ON auth.id = a.authority_id
            WHERE auth.code NOT IN ({placeholders})
            """,
            CANONICAL_AUTHORITY_CODES,
        ).fetchone()[0]
        if leftover:
            raise RuntimeError(f'Cleanup incomplete: {leftover} non-canonical approval(s) remain')

        kept_approvals = conn.execute('SELECT COUNT(*) FROM approvals').fetchone()[0]
        kept_projects = conn.execute('SELECT COUNT(*) FROM projects').fetchone()[0]
        kept_users = conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        kept_authorities = conn.execute('SELECT COUNT(*) FROM authorities').fetchone()[0]

        conn.commit()
    except Exception:
        conn.rollback()
        conn.close()
        raise

    conn.close()
    return {
        'database': target,
        'backup': backup_path,
        'noncanonical_approvals': [
            {
                'id': int(r['id']),
                'approval_code': r['approval_code'],
                'authority_code': r['authority_code'],
                'authority_short_name': r['short_name'],
            }
            for r in approval_rows
        ],
        'planned': planned,
        'deleted': deleted,
        'preserved': {
            'approvals': kept_approvals,
            'projects': kept_projects,
            'users': kept_users,
            'authorities': kept_authorities,
        },
        'canonical_authority_codes': list(CANONICAL_AUTHORITY_CODES),
    }


def main():
    report = cleanup()
    print('Legal Approvals: non-canonical approval cleanup')
    print(f"  database : {report['database']}")
    print(f"  backup   : {report['backup']}")
    print(f"  canonical codes: {', '.join(report['canonical_authority_codes'])}")
    print()
    print('Removed approvals:')
    if not report['noncanonical_approvals']:
        print('  (none)')
    for row in report['noncanonical_approvals']:
        print(
            f"  #{row['id']} {row['approval_code']} — {row['authority_code']} "
            f"({row['authority_short_name']})"
        )
    print()
    print('Deleted counts:')
    order = (
        'approvals', 'renewals', 'notifications',
        'notification_reads', 'notification_dismissals', 'notification_unreads',
        'documents', 'activity_logs', 'verified_deadlines',
        'expedite_requests', 'approval_reviews', 'email_dispatches', 'approval_assignees',
        'legacy_authorities_removed',
    )
    for key in order:
        print(f"  {key}: {report['deleted'].get(key, 0)}")
    retained = report['deleted'].get('legacy_authorities_retained_with_history', 0)
    if retained:
        print(f'  legacy_authorities_retained_with_history: {retained}')
    print()
    print('Preserved:')
    for key, value in report['preserved'].items():
        print(f'  {key}: {value}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
