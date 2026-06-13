"""Emit P1 summary and P0 row chunks for tabular sheets."""

from __future__ import annotations

from typing import Generator

import pandas as pd

from local_rag.ingest.tabular.chunk_emitters_sheet import yield_single_sheet_chunks
from local_rag.logger import log


def yield_sheet_chunks(
    name: str,
    ext: str,
    sheets: dict[str, pd.DataFrame],
    *,
    source_encoding: str | None = None,
    sheet_meta: dict[str, dict] | None = None,
) -> Generator[tuple[str, dict], None, None]:
    """Emit summary + strategy-specific chunks for all sheets."""
    if not sheets:
        log.warning("  [WARN] No readable sheets found in %s", name)
        return
    total = len(sheets)
    sheet_meta = sheet_meta or {}
    for sheet_idx, (sheet_name, raw_df) in enumerate(sheets.items(), start=1):
        yield from yield_single_sheet_chunks(
            name,
            ext,
            sheet_name,
            raw_df,
            sheet_idx,
            total,
            source_encoding=source_encoding,
            per_sheet_meta=sheet_meta.get(sheet_name) or {},
        )
