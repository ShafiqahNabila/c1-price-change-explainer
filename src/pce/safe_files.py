"""Safe file access: type and size limits, zip-bomb guard, formulas never evaluated.

The system only ever READS the legacy export folder and the company folder.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

import openpyxl

MAX_FILE_BYTES = 10 * 1024 * 1024          # 10 MB per file
MAX_UNZIPPED_BYTES = 80 * 1024 * 1024      # xlsx is a zip: guard against zip bombs
ALLOWED_EXCEL = {".xlsx", ".xlsm"}
ALLOWED_TEXT = {".csv", ".txt"}


class UnsafeFileError(Exception):
    pass


def check_file(path: Path, allowed: set[str]) -> None:
    if path.is_symlink():
        raise UnsafeFileError(f"{path.name}: symbolic links are not read")
    if path.suffix.lower() not in allowed:
        raise UnsafeFileError(f"{path.name}: file type {path.suffix} is not accepted")
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise UnsafeFileError(f"{path.name}: {size} bytes is over the {MAX_FILE_BYTES} byte limit")
    if size == 0:
        raise UnsafeFileError(f"{path.name}: file is empty")


def read_text(path: Path) -> str:
    check_file(path, ALLOWED_TEXT)
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise UnsafeFileError(f"{path.name}: unknown text encoding")


def open_workbook(path: Path):
    """Open an Excel file read-only for values.

    data_only=True returns the value Excel last saved for a formula cell; the formula
    itself is never evaluated or executed. A second pass records which cells held
    formulas so they can be flagged.
    """
    check_file(path, ALLOWED_EXCEL)
    try:
        with zipfile.ZipFile(path) as zf:
            total = sum(i.file_size for i in zf.infolist())
            if total > MAX_UNZIPPED_BYTES:
                raise UnsafeFileError(f"{path.name}: expands to {total} bytes, refused")
    except zipfile.BadZipFile as exc:
        raise UnsafeFileError(f"{path.name}: not a valid Excel file") from exc
    try:
        values = openpyxl.load_workbook(path, data_only=True, read_only=False)
        formulas = openpyxl.load_workbook(path, data_only=False, read_only=False)
    except Exception as exc:  # malformed workbook
        raise UnsafeFileError(f"{path.name}: could not be opened ({type(exc).__name__})") from exc
    return values, formulas


def formula_cells(ws_formulas) -> set[tuple[int, int]]:
    out = set()
    for row in ws_formulas.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("="):
                out.add((c.row, c.column))
    return out


def csv_safe(text) -> str:
    """Neutralise spreadsheet formula injection when we WRITE text into CSV/Excel output."""
    s = "" if text is None else str(text)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s
