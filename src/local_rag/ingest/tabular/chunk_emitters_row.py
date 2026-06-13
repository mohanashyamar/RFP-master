"""Row, section-label, and column-slice chunk emitters."""

from __future__ import annotations

import dataclasses
from typing import Generator

import pandas as pd

from local_rag.ingest.tabular.chunk_emitters_meta import meta_base
from local_rag.ingest.tabular.constants import (
    _ABSENT_IN_MAX_COLUMNS,
    _RERANK_TEXT_MAX_CHARS,
    _ROW_MIN_EMBED_CHARS,
)
from local_rag.ingest.tabular.normalize import is_section_label_row
from local_rag.ingest.tabular.shape_detect import group_label_for_row
from local_rag.ingest.tabular.text_format import row_to_embed_body, row_to_rerank_text
from local_rag.ingest.tabular.types import NormalizeStats
from local_rag.logger import log


@dataclasses.dataclass(frozen=True)
class RowChunkContext:
    name: str
    sheet_name: str
    headers: list[str]
    ext: str
    sheet_idx: int
    total: int
    anchor_header: str | None
    inline_ctx: str
    omit_empty: bool = False
    group_columns: tuple[str, ...] = ()
    category_column: str | None = None
    source_row_base: int = 1
    stats: NormalizeStats | None = None
    meta_extra: dict | None = None


def _record_min_chars_drop(stats: NormalizeStats | None) -> None:
    if stats is not None:
        stats.rows_dropped_min_chars += 1


def _section_label_chunk(
    row: pd.Series,
    row_index: int,
    ctx: RowChunkContext,
    meta: dict,
) -> tuple[str, dict] | None:
    if not is_section_label_row(row):
        return None
    label = next(str(v).strip() for v in row if str(v).strip())
    body = f"[Source: {ctx.name} | Sheet: {ctx.sheet_name}]\nSection: {label}"
    chunk_text = f"{ctx.inline_ctx}\n{body}"
    if len(chunk_text.strip()) < _ROW_MIN_EMBED_CHARS:
        _record_min_chars_drop(ctx.stats)
        return None
    if ctx.stats is not None:
        ctx.stats.section_labels_emitted += 1
    return chunk_text, {
        **meta,
        "chunk_kind": "section_label",
        "row_index": row_index,
        "source_row": ctx.source_row_base + row_index - 1,
        "section_id": f"{ctx.name}:{ctx.sheet_name}:{label[:40]}",
        "rerank_text": body[:_RERANK_TEXT_MAX_CHARS],
    }


def _apply_truncation_meta(
    row_meta: dict,
    *,
    was_truncated: bool,
    truncated_fields: list[str],
    rerank_fields: list[str],
    truncated_chars: int,
    rerank_removed: int,
) -> None:
    if was_truncated:
        row_meta["truncated"] = True
    all_fields = list(dict.fromkeys(truncated_fields + rerank_fields))
    if all_fields:
        row_meta["truncated_fields"] = ",".join(all_fields)
    total_removed = truncated_chars + rerank_removed
    if total_removed:
        row_meta["truncated_chars"] = total_removed


def _apply_absent_in_meta(
    row_meta: dict,
    absent_in: list[str],
    sheet_name: str,
    row_index: int,
) -> None:
    if not absent_in:
        return
    truncated_absent = len(absent_in) > _ABSENT_IN_MAX_COLUMNS
    row_meta["absent_in"] = ",".join(absent_in[:_ABSENT_IN_MAX_COLUMNS])
    if not truncated_absent:
        return
    row_meta["absent_in_truncated"] = True
    row_meta["absent_in_count"] = len(absent_in)
    log.warning(
        "    Sheet '%s' row %d: absent_in truncated to %d of %d columns",
        sheet_name,
        row_index,
        _ABSENT_IN_MAX_COLUMNS,
        len(absent_in),
    )


def _data_row_chunk(
    row: pd.Series,
    row_index: int,
    ctx: RowChunkContext,
    meta: dict,
    df: pd.DataFrame,
) -> tuple[str, dict] | None:
    row_text, was_truncated, absent_in, truncated_fields, truncated_chars = row_to_embed_body(
        ctx.name,
        ctx.sheet_name,
        ctx.headers,
        row,
        anchor_header=ctx.anchor_header,
        omit_empty=ctx.omit_empty,
        df=df,
    )
    if len(row_text.strip()) < _ROW_MIN_EMBED_CHARS:
        _record_min_chars_drop(ctx.stats)
        return None
    chunk_text = f"{ctx.inline_ctx}\n{row_text}"
    rerank_text, rerank_fields, rerank_removed = row_to_rerank_text(
        ctx.sheet_name,
        ctx.headers,
        row,
        anchor_header=ctx.anchor_header,
        df=df,
    )
    row_meta: dict = {
        **meta,
        "chunk_kind": "row",
        "row_index": row_index,
        "source_row": ctx.source_row_base + row_index - 1,
        "rerank_text": rerank_text,
        "columns": ",".join(ctx.headers),
    }
    group_columns = ctx.group_columns or (
        (ctx.category_column,) if ctx.category_column else ()
    )
    group_label = group_label_for_row(ctx.headers, row, group_columns)
    if group_label:
        row_meta["group_label"] = group_label
    _apply_truncation_meta(
        row_meta,
        was_truncated=was_truncated,
        truncated_fields=truncated_fields,
        rerank_fields=rerank_fields,
        truncated_chars=truncated_chars,
        rerank_removed=rerank_removed,
    )
    _apply_absent_in_meta(row_meta, absent_in, ctx.sheet_name, row_index)
    return chunk_text, row_meta


def yield_row_chunks(
    ctx: RowChunkContext,
    df: pd.DataFrame,
) -> Generator[tuple[str, dict], None, None]:
    meta = meta_base(
        ctx.name,
        ctx.ext,
        ctx.sheet_idx,
        ctx.total,
        ctx.sheet_name,
        **(ctx.meta_extra or {}),
    )
    for row_index, (_, row) in enumerate(df.iterrows(), start=1):
        section = _section_label_chunk(row, row_index, ctx, meta)
        if section is not None:
            yield section
            continue
        data = _data_row_chunk(row, row_index, ctx, meta, df)
        if data is not None:
            yield data


def _metric_value_pairs(
    df: pd.DataFrame,
    label_col: str,
    col: str,
    headers: list[str],
) -> list[str]:
    pairs: list[str] = []
    for _, row in df.iterrows():
        metric = str(row[label_col]).strip() if label_col in headers else ""
        val = str(row[col]).strip()
        if metric and val:
            pairs.append(f"{metric}: {val}")
    return pairs


def yield_column_slice_chunks(
    name: str,
    sheet_name: str,
    headers: list[str],
    df: pd.DataFrame,
    value_columns: tuple[str, ...],
    *,
    ext: str,
    sheet_idx: int,
    total: int,
    inline_ctx: str,
    meta_extra: dict | None = None,
) -> Generator[tuple[str, dict], None, None]:
    if not value_columns:
        return
    label_col = headers[0] if headers else "Metric"
    meta = meta_base(name, ext, sheet_idx, total, sheet_name, **(meta_extra or {}))
    for col_index, col in enumerate(value_columns, start=1):
        if col not in df.columns:
            continue
        pairs = _metric_value_pairs(df, label_col, col, headers)
        if not pairs:
            continue
        body = f"[Source: {name} | Sheet: {sheet_name}]\nPeriod: {col}\n" + "\n".join(pairs[:50])
        chunk_text = f"{inline_ctx}\n{body}"
        yield chunk_text, {
            **meta,
            "chunk_kind": "column_slice",
            "period": col,
            "column_index": col_index,
            "rerank_text": body[:_RERANK_TEXT_MAX_CHARS],
        }
