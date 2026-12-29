"""
Small helpers shared by the reports and the audit export.
"""
import csv
import io
import re

# A spreadsheet treats a cell that starts with one of these as a formula. Report and audit
# exports contain text people typed (remarks, comments, names), so such cells are neutralised
# with a leading apostrophe instead of being left to run when the file is opened in Excel.
_FORMULA_STARTS = ('=', '+', '-', '@', '\t', '\r')
_DAY = re.compile(r'^(\d{4})-(\d{2})-(\d{2})')
_STAMP = re.compile(r'^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})')


def fmt_day(value, empty=''):
    """Display a stored YYYY-MM-DD (or date) as DD/MM/YYYY for user-facing exports."""
    if value is None or value == '':
        return empty
    if hasattr(value, 'strftime'):
        return value.strftime('%d/%m/%Y')
    match = _DAY.match(str(value).strip())
    return f'{match.group(3)}/{match.group(2)}/{match.group(1)}' if match else str(value)


def fmt_stamp(value, empty=''):
    """Display a stored timestamp as 'DD/MM/YYYY, HH:MM' for user-facing exports."""
    if value is None or value == '':
        return empty
    match = _STAMP.match(str(value).strip())
    if match:
        return f'{fmt_day(match.group(1))}, {match.group(2)}'
    return fmt_day(value, empty) or str(value)


def csv_safe(value):
    """A CSV cell value that a spreadsheet will show as text. Numbers, None and dates are unchanged."""
    if isinstance(value, str) and value.startswith(_FORMULA_STARTS):
        return "'" + value
    return value


def csv_response_text(header, rows):
    """RFC-4180 CSV text for a header row and an iterable of rows, with every cell made safe."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    for row in rows:
        writer.writerow([csv_safe(cell) for cell in row])
    return out.getvalue()
