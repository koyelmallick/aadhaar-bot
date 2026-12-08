"""Read and write the Google Sheet."""

from __future__ import annotations

import logging
from functools import lru_cache

import gspread
from gspread.utils import rowcol_to_a1

import config
import fields

log = logging.getLogger(__name__)


class SheetError(Exception):
    """Something is wrong with the sheet setup - message is user-facing."""


def service_account_email() -> str:
    try:
        return config.google_credentials().get("client_email", "?")
    except Exception:
        return "?"


@lru_cache(maxsize=1)
def _client() -> gspread.Client:
    try:
        return gspread.service_account_from_dict(config.google_credentials())
    except Exception as exc:
        raise SheetError(f"Google credentials are not valid: {exc}") from exc


@lru_cache(maxsize=1)
def worksheet() -> gspread.Worksheet:
    if not config.SHEET_ID:
        raise SheetError("SHEET_ID is not set.")
    try:
        book = _client().open_by_key(config.SHEET_ID)
    except gspread.exceptions.APIError as exc:
        raise SheetError(_api_hint(exc)) from exc
    try:
        return book.worksheet(config.SHEET_TAB)
    except gspread.exceptions.WorksheetNotFound as exc:
        names = ", ".join(w.title for w in book.worksheets())
        raise SheetError(
            f'There is no tab named "{config.SHEET_TAB}" in that spreadsheet. '
            f"Tabs it does have: {names}. Set SHEET_TAB to one of them."
        ) from exc


@lru_cache(maxsize=1)
def headers() -> list[str]:
    """Row 1 of the sheet. Falls back to row 2 if row 1 is a title row."""
    try:
        first = worksheet().row_values(1)
    except gspread.exceptions.APIError as exc:
        raise SheetError(_api_hint(exc)) from exc
    if _looks_like_header(first):
        return first
    second = worksheet().row_values(2)
    if _looks_like_header(second):
        log.warning("Your headers are on row 2, not row 1. Using row 2.")
        return second
    raise SheetError(
        "Row 1 of your sheet does not contain the expected column names. "
        "Expected at least: " + ", ".join(c for c, _ in fields.FIELDS.values())
    )


@lru_cache(maxsize=1)
def column_map() -> dict[str, int]:
    try:
        return fields.header_lookup(headers())
    except KeyError as exc:
        raise SheetError(str(exc.args[0])) from exc


def _looks_like_header(row: list[str]) -> bool:
    try:
        fields.header_lookup(row)
        return True
    except KeyError:
        return False


def width() -> int:
    return len(headers())


def row_link(row: int | None = None) -> str:
    url = f"https://docs.google.com/spreadsheets/d/{config.SHEET_ID}/edit"
    try:
        url += f"#gid={worksheet().id}"
    except Exception:
        return url
    return url


def find_row(aadhaar: str) -> int | None:
    """Row number of an existing row with this Aadhaar number, else None."""
    key = fields.aadhaar_key(aadhaar)
    if not key:
        return None
    col = column_map()["aadhaar_number"]
    try:
        values = worksheet().col_values(col)
    except gspread.exceptions.APIError as exc:
        raise SheetError(_api_hint(exc)) from exc
    for index, value in enumerate(values, start=1):
        if fields.aadhaar_key(value) == key:
            return index
    return None


def save(values: dict[str, str]) -> tuple[int, bool]:
    """Write one candidate. Returns (row number, created_new_row)."""
    ws = worksheet()
    cmap = column_map()
    ensure_text_columns(ws, cmap)

    existing = find_row(values.get("aadhaar_number", ""))
    try:
        if existing:
            # Overwrite the columns this bot owns, so a "Fix" before Save is
            # honoured. Every other column (department, bank, managers) is
            # never touched. Empty reads are skipped, so a re-scan that misses
            # the father's name cannot erase the one already stored.
            _write_fields(ws, existing, values, cmap)
            return existing, False

        target, is_template = _pick_target_row(ws)
        # On one of your pre-filled "Others" rows, only the empty cells are
        # filled: department, designation, managers and anything else you have
        # already typed stay exactly as they are.
        _write_fields(ws, target, values, cmap, only_if_empty=is_template)
        return target, True
    except gspread.exceptions.APIError as exc:
        raise SheetError(_api_hint(exc)) from exc


def _write_fields(
    ws: gspread.Worksheet,
    row: int,
    values: dict[str, str],
    cmap: dict[str, int],
    only_if_empty: bool = False,
) -> None:
    """Write just the columns this bot owns, one cell at a time.

    With only_if_empty, a cell you already filled is left alone.
    """
    updates = []
    current: list[str] = ws.row_values(row) if only_if_empty else []
    for key, col in cmap.items():
        new = values.get(key, "") or ""
        if not new:
            continue
        if only_if_empty and col <= len(current) and str(current[col - 1]).strip():
            continue
        updates.append({"range": rowcol_to_a1(row, col), "values": [[new]]})
    if updates:
        ws.batch_update(updates, value_input_option="RAW")


def _pick_target_row(ws: gspread.Worksheet) -> tuple[int, bool]:
    """Where the next candidate goes: (row, is_template_row)."""
    if config.FILL_TEMPLATE_ROWS:
        row = _first_template_row(ws)
        if row:
            return row, True
    return _next_free_row(ws), False


def _first_template_row(ws: gspread.Worksheet) -> int | None:
    """First row whose first column is "Others" and which has no name yet.

    In the hiring file every candidate row begins with "Others" in Team Tag and
    carries pre-filled department and reporting-manager columns. Those rows are
    the placeholders to fill, not blank rows at the bottom.
    """
    try:
        first_col = ws.col_values(1)
        names = ws.col_values(2)
    except gspread.exceptions.APIError:
        return None

    for i, value in enumerate(first_col, start=1):
        if i == 1:
            continue  # header
        if str(value).strip().lower() != "others":
            continue
        name = names[i - 1] if i - 1 < len(names) else ""
        if not str(name).strip():
            return i
    return None


def _next_free_row(ws: gspread.Worksheet) -> int:
    """The first row below the data that is completely empty.

    Checks the columns that always carry a value in this sheet (Team Tag,
    Candidate Name, Aadhar No), then walks down until a row is truly empty.
    """
    highest = 1
    for col in (1, 2, 34):
        try:
            highest = max(highest, len(ws.col_values(col)))
        except gspread.exceptions.APIError:
            pass

    target = highest + 1
    for _ in range(10):
        try:
            if not any(str(v).strip() for v in ws.row_values(target)):
                return target
        except gspread.exceptions.APIError:
            return target
        target += 1
    return target


def delete_row(row: int) -> None:
    try:
        worksheet().delete_rows(row)
    except gspread.exceptions.APIError as exc:
        raise SheetError(_api_hint(exc)) from exc


_format_done = False


def ensure_text_columns(ws: gspread.Worksheet, cmap: dict[str, int] | None = None) -> None:
    """Aadhaar/PAN/DOB must be stored as text, or Sheets eats leading zeros."""
    global _format_done
    if _format_done:
        return
    cmap = cmap or column_map()
    for key in ("aadhaar_number", "pincode", "dob"):
        col = cmap.get(key)
        if not col:
            continue
        letter = rowcol_to_a1(1, col).rstrip("1234567890")
        try:
            ws.format(f"{letter}:{letter}", {"numberFormat": {"type": "TEXT"}})
        except Exception as exc:  # formatting is a nicety, never block a save
            log.warning("Could not format column %s as text: %s", letter, exc)
    _format_done = True


def _api_hint(exc: Exception) -> str:
    text = str(exc)
    if "PERMISSION_DENIED" in text or "403" in text:
        return (
            "Google says permission denied. Share the spreadsheet with this "
            f"email as Editor: {service_account_email()}"
        )
    if "NOT_FOUND" in text or "404" in text:
        return "SHEET_ID looks wrong. It is the long id in the spreadsheet URL."
    return f"Google Sheets error: {text}"
