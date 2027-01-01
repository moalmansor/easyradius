"""Reads and writes CSV and Excel files. What people upload is never trusted."""

import csv
import io
import zipfile
from collections.abc import Iterable, Sequence

from .errors import AppError

MAX_ROWS = 5000
MAX_CELL = 2000
_MAX_UNPACKED = 60_000_000
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def safe_cell(value: object) -> str:
    """A cell that starts like a formula could run in a spreadsheet, so it gets a leading apostrophe."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.lstrip()[:1] in {"=", "+", "-", "@", "\t"} else text


def _cell(value: object) -> str:
    import datetime as dt

    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        value = value.date() if value.time() == dt.time() else value.isoformat(" ", "minutes")
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # Excel keeps the student number 1204 as 1204.0
    return str(value).replace("\0", "").strip()[:MAX_CELL]


def _xlsx(content: bytes) -> list[list[str]]:
    import openpyxl

    try:
        with zipfile.ZipFile(io.BytesIO(content)) as packed:
            # A small file can unpack to many gigabytes.
            if sum(f.file_size for f in packed.infolist()) > _MAX_UNPACKED:
                raise AppError("file_too_large", rows=MAX_ROWS)
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        found = []
        for row in sheet.iter_rows(max_col=40, values_only=True):
            found.append([_cell(v) for v in row])
            if len(found) > MAX_ROWS * 2:
                raise AppError("file_too_large", rows=MAX_ROWS)
        return found
    except AppError:
        raise
    except Exception as error:  # a broken file fails in many ways
        raise AppError("file_unreadable") from error


def _csv(content: bytes) -> list[list[str]]:
    for encoding in ("utf-8-sig", "utf-16" if content[:2] in {b"\xff\xfe", b"\xfe\xff"} else "cp1256"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise AppError("file_unreadable")
    first = text.lstrip().split("\n", 1)[0]
    delimiter = max(",;\t", key=first.count)
    try:
        rows = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        found = []
        for row in rows:
            found.append([_cell(v) for v in row[:40]])
            if len(found) > MAX_ROWS * 2:
                raise AppError("file_too_large", rows=MAX_ROWS)
        return found
    except csv.Error as error:
        raise AppError("file_unreadable") from error


def read(content: bytes) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """The headings, and every row that is not empty, with its number in the file."""
    if not content:
        raise AppError("file_unreadable")
    lines = _xlsx(content) if content[:2] == b"PK" else _csv(content)
    rows = [(number, row) for number, row in enumerate(lines, 1) if any(row)]
    if len(rows) < 2:
        raise AppError("file_empty")
    if len(rows) - 1 > MAX_ROWS:
        raise AppError("file_too_large", rows=MAX_ROWS)
    return rows[0][1], rows[1:]


def write_csv(rows: Iterable[Sequence[object]]) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows([safe_cell(v) for v in row] for row in rows)
    return ("\ufeff" + out.getvalue()).encode()  # the mark makes spreadsheets read Arabic correctly


def write_xlsx(rows: Sequence[Sequence[str]], *, right_to_left: bool = False) -> bytes:
    import openpyxl
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None  # a new book has one sheet
    sheet.sheet_view.rightToLeft = right_to_left
    for row in rows:
        sheet.append([safe_cell(v) for v in row])
    for place in range(1, len(rows[0]) + 1):
        sheet.cell(1, place).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(place)].width = 22
        for line in range(1, 1000):
            sheet.cell(line, place).number_format = "@"  # text: keeps 007 as 007
    sheet.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def write_sheet(rows: Sequence[Sequence[object]], *, right_to_left: bool = False) -> bytes:
    """For reports: numbers stay numbers, so that people can add them up."""
    import openpyxl
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None  # a new book has one sheet
    sheet.sheet_view.rightToLeft = right_to_left
    for row in rows:
        sheet.append([v if isinstance(v, int | float) else safe_cell(v) for v in row])
    for place in range(1, len(rows[0]) + 1):
        sheet.cell(1, place).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(place)].width = 22
    sheet.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
