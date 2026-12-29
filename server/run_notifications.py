"""
Run the daily reminder check by hand (for testing) or from the Windows Task Scheduler.

    python run_notifications.py                    run the check for today
    python run_notifications.py --date 2026-11-25  run it as if today were that date
    python run_notifications.py --dry-run          show in-app notifications and planned SMTP emails; write nothing
    python run_notifications.py --dry-run --date 2026-11-25

It uses the database named by CSCD_DATABASE_PATH (see run_notification_check.bat, which sets the
development database) and refuses the original legal_approvals.db and anything inside OneDrive.
Running it more than once for the same date never creates duplicate notifications.
Note that --date writes real notifications into that database dated for that day.
--dry-run also lists planned deadline / validity / renewal emails (recipient, approval, type,
target date) without sending mail or writing email_dispatches.
"""
import argparse
import sys
from datetime import datetime

from database import ConfigurationError, get_db_connection, get_db_path, init_db, protected_database_reason
from notifications import app_today, parse_date, run_notification_check

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--date', help='pretend today is this date (YYYY-MM-DD)')
    parser.add_argument('--dry-run', action='store_true', help='print what would be created without writing')
    args = parser.parse_args(argv)

    try:
        path = get_db_path()
    except ConfigurationError as exc:
        print(f'Refusing to run: {exc}')
        return 2
    reason = protected_database_reason(path)
    if reason:
        print(f'Refusing to run: {reason}')
        return 2

    if args.date:
        today = parse_date(args.date)
        if today is None:
            print(f'--date must be a valid date in YYYY-MM-DD format, got {args.date!r}.')
            return 2
    else:
        today = app_today()

    init_db(path)  # makes sure the reminder columns exist (additive and idempotent; no data changes)
    conn = get_db_connection(path)
    try:
        maintenance = None
        if not args.dry_run:
            # Automatic expiry and priority escalation for that date, before the reminders.
            from workflow import run_maintenance
            maintenance = run_maintenance(conn, today, force=True)
        result = run_notification_check(conn, today=today, trigger='command line', dry_run=args.dry_run)
        users = {r['id']: f"{r['name']} ({r['role']})" for r in conn.execute('SELECT id, name, role FROM users')}
    finally:
        conn.close()

    print(f"Database: {path}")
    print(f"Check date: {result['run_date']}{'  (DRY RUN - nothing written)' if args.dry_run else ''}")
    if maintenance:
        print(f"Automatic updates: {maintenance['expired']} approval(s) expired, "
              f"{maintenance['priority_changed']} priority change(s) ({maintenance['escalated']} escalated).")
    verb = 'Would create' if args.dry_run else 'Created'
    print(f"{verb} {result['created']} notification(s); {result['duplicates']} already existed.")
    for item in result['notifications']:
        who = users.get(item['recipient_user_id'], f"user {item['recipient_user_id']}")
        print(f"  - {who}: {item['title']}  [{item['reminder_type']} / {item['milestone']}]")

    email_result = result.get('emails') or {}
    email_rows = email_result.get('emails') if isinstance(email_result, dict) else None
    if email_rows is not None:
        planned = email_result.get('planned', len(email_rows))
        would = email_result.get('sent', 0)
        skipped = email_result.get('skipped', 0)
        failed = email_result.get('failed', 0)
        disabled = email_result.get('disabled')
        if args.dry_run:
            print(f"Would email {would} recipient(s); {skipped} already sent; {planned} planned total.")
            if disabled:
                print("  SMTP is disabled or not configured — listing planned recipients only (nothing would be sent).")
        else:
            print(f"Emailed {would} recipient(s); {failed} failed; {skipped} already sent; {planned} planned total.")
            if disabled:
                print("  SMTP is disabled or not configured — no messages were sent.")
        for item in email_rows:
            code = item.get('approval_code') or f"approval {item.get('approval_id')}"
            who = f"{item.get('recipient_name') or 'Unknown'} <{item.get('recipient_email')}> ({item.get('recipient_role')})"
            status = item.get('status') or ''
            note = ''
            if status == 'already_sent':
                note = ' [already sent]'
            elif status == 'dry_run_disabled':
                note = ' [SMTP disabled]'
            elif status == 'failed':
                note = f" [failed: {item.get('error') or 'unknown error'}]"
            print(f"  - {who}: {code}  [{item.get('reminder_type')} / {item.get('milestone')}]  "
                  f"target {item.get('target_date')}{note}")
    elif args.dry_run:
        print('Would email: (email planning unavailable)')
    return 0

if __name__ == '__main__':
    sys.exit(main())

