"""OpenPyXL merge-flatten helpers for tabular Excel ingest."""

from __future__ import annotations

from typing import Any

import pandas as pd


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


def read_frames_from_workbook(xl: pd.ExcelFile) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for sname in xl.sheet_names:
        out[sname] = pd.read_excel(
            xl, sheet_name=sname, dtype=str, keep_default_na=False,
        )
    return out
