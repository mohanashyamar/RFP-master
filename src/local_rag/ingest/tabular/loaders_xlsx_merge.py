"""OpenPyXL merge-flatten helpers for tabular Excel ingest."""

from __future__ import annotations

import os
from typing import Any

import pandas as pd

_DEFAULT_MAX_EXCEL_ROWS = 100_000
_DEFAULT_MAX_EXCEL_COLS = 500


def excel_max_rows() -> int:
    raw = os.getenv("INGEST_EXCEL_MAX_ROWS", str(_DEFAULT_MAX_EXCEL_ROWS)).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return _DEFAULT_MAX_EXCEL_ROWS


def excel_max_cols() -> int:
    raw = os.getenv("INGEST_EXCEL_MAX_COLS", str(_DEFAULT_MAX_EXCEL_COLS)).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return _DEFAULT_MAX_EXCEL_COLS


def unmerge_worksheet_cells(ws) -> None:
    for mr in tuple(ws.merged_cells.ranges):
        val = ws.cell(row=mr.min_row, column=mr.min_col).value
        rng = str(mr)
        ws.unmerge_cells(rng)
        for row in range(mr.min_row, mr.max_row + 1):
            for col in range(mr.min_col, mr.max_col + 1):
                ws.cell(row=row, column=col).value = val


def excel_table_meta_for_sheet(ws) -> dict[str, Any] | None:
    for table in ws.tables.values():
        display = str(getattr(table, "displayName", "") or getattr(table, "name", "")).strip()
        if display:
            return {"excel_table_name": display}
    return None


def _cell_to_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def worksheet_to_dataframe(
    ws,
    *,
    max_rows: int | None = None,
    max_cols: int | None = None,
) -> pd.DataFrame:
    """Convert an openpyxl worksheet directly to a string DataFrame without BytesIO round-trip."""
    row_cap = excel_max_rows() if max_rows is None else max(1, max_rows)
    col_cap = excel_max_cols() if max_cols is None else max(1, max_cols)
    rows: list[list[str]] = []
    max_non_empty_col = 0
    effective_max_row = min(ws.max_row or 0, row_cap + 1)
    effective_max_col = min(ws.max_column or 0, col_cap)
    if effective_max_row <= 0 or effective_max_col <= 0:
        return pd.DataFrame()
    for row_idx, raw_row in enumerate(ws.iter_rows(max_row=effective_max_row, max_col=effective_max_col, values_only=True)):
        if row_idx >= row_cap + 1:
            break
        str_row = [_cell_to_str(cell) for cell in raw_row]
        last_non_empty = 0
        for idx, cell in enumerate(str_row, start=1):
            if cell != "":
                last_non_empty = idx
        if last_non_empty > max_non_empty_col:
            max_non_empty_col = last_non_empty
        rows.append(str_row)

    # Trim trailing completely empty rows
    while rows and all(c == "" for c in rows[-1]):
        rows.pop()
    if not rows or max_non_empty_col == 0:
        return pd.DataFrame()

    trimmed = [r[:max_non_empty_col] for r in rows]
    raw_headers = trimmed[0]
    # Match pandas read_excel unnamed column naming convention
    seen_headers: dict[str, int] = {}
    columns: list[str] = []
    for idx, h in enumerate(raw_headers):
        base = h if h != "" else f"Unnamed: {idx}"
        count = seen_headers.get(base, 0)
        seen_headers[base] = count + 1
        columns.append(base if count == 0 else f"{base}.{count}")
    data_rows = trimmed[1:]
    return pd.DataFrame(data_rows, columns=columns, dtype=str)


def read_frames_from_workbook(xl: pd.ExcelFile) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for sname in xl.sheet_names:
        out[sname] = pd.read_excel(
            xl, sheet_name=sname, dtype=str, keep_default_na=False,
        )
    return out
