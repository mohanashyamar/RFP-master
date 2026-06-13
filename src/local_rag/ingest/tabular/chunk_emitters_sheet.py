"""Per-sheet orchestration for tabular chunk emission."""

from __future__ import annotations

from typing import Generator

import pandas as pd

from local_rag.ingest.tabular.chunk_emitters_meta import meta_base
from local_rag.ingest.tabular.chunk_emitters_preamble import yield_preamble_chunks
from local_rag.ingest.tabular.chunk_emitters_row import (
    RowChunkContext,
    yield_column_slice_chunks,
    yield_row_chunks,
)
from local_rag.ingest.tabular.constants import _RERANK_TEXT_MAX_CHARS
from local_rag.ingest.tabular.normalize import (
    extract_flat_preamble,
    normalize_tabular_dataframe,
    propagate_group_label_column,
    split_two_zone_sheet,
)
from local_rag.ingest.tabular.shape_detect import detect_category_column
from local_rag.ingest.tabular.shape_routing import effective_chunk_shape, resolve_emit_shape
from local_rag.ingest.tabular.tabular_config import resolve_sheet_config
from local_rag.ingest.tabular.text_format import (
    make_sheet_summary,
    one_line_sheet_context,
    resolve_anchor_header,
)
from local_rag.ingest.tabular.types import NormalizeStats, ShapeReport, SheetShapeType
from local_rag.logger import log


def _extract_preamble_and_table(
    raw_df: pd.DataFrame,
    shape: ShapeReport,
    emit_shape: ShapeReport,
    stats: NormalizeStats,
    sheet_name: str,
) -> tuple[list[str], pd.DataFrame, int]:
    if shape.shape_type == SheetShapeType.TWO_ZONE:
        preamble, working_df, divider = split_two_zone_sheet(raw_df)
        stats.preamble_rows = len(preamble)
        stats.preamble_rows_emitted = len(preamble)
        zone_offset = divider + 1 if divider >= 0 else 0
        if divider >= 0:
            log.info(
                f"    Sheet '{sheet_name}': two-zone split at row {divider}, "
                f"{len(preamble)} preamble line(s), table shape={emit_shape.shape_type.value}",
            )
        return preamble, working_df, zone_offset
    flat_pre, working_df, pre_skip = extract_flat_preamble(raw_df)
    preamble: list[str] = []
    zone_offset = 0
    if flat_pre:
        preamble = flat_pre
        stats.preamble_rows = len(flat_pre)
        stats.preamble_rows_emitted = len(flat_pre)
        zone_offset = pre_skip
        log.info(
            "    Sheet '%s': flat preamble %d line(s) above header at row %d",
            sheet_name,
            len(flat_pre),
            pre_skip,
        )
    return preamble, working_df, zone_offset


def _normalize_sheet_dataframe(
    working_df: pd.DataFrame,
    emit_shape: ShapeReport,
    zone_offset: int,
    stats: NormalizeStats,
) -> pd.DataFrame:
    stats.source_row_base = zone_offset + 1
    matrix_mode = emit_shape.shape_type == SheetShapeType.MATRIX
    df = normalize_tabular_dataframe(
        working_df,
        matrix_mode=matrix_mode,
        stats=stats,
    )
    stats.source_row_base = zone_offset + stats.rows_dropped_above_header + 1
    for col in emit_shape.group_columns:
        df = propagate_group_label_column(df, col)
    return df


def _yield_table_summary(
    name: str,
    sheet_name: str,
    headers: list[str],
    df: pd.DataFrame,
    meta: dict,
) -> Generator[tuple[str, dict], None, None]:
    if df.empty:
        return
    summary, summary_meta = make_sheet_summary(name, sheet_name, headers, df)
    summary_rerank = (
        summary if len(summary) <= _RERANK_TEXT_MAX_CHARS
        else summary[:_RERANK_TEXT_MAX_CHARS] + "..."
    )
    summary_payload: dict = {
        **meta,
        "chunk_kind": "summary",
        "zone": "table",
        "rerank_text": summary_rerank,
    }
    if summary_meta.get("columns"):
        summary_payload["columns"] = ",".join(summary_meta["columns"])
    if summary_meta.get("column_types_json"):
        summary_payload["column_types_json"] = summary_meta["column_types_json"]
    yield summary, summary_payload


def yield_group_summary_chunks(
    name: str,
    sheet_name: str,
    headers: list[str],
    df: pd.DataFrame,
    group_col: str,
    *,
    ext: str,
    sheet_idx: int,
    total: int,
    inline_ctx: str,
    max_rows: int,
    meta_extra: dict | None = None,
) -> Generator[tuple[str, dict], None, None]:
    if group_col not in df.columns:
        return
    meta = meta_base(name, ext, sheet_idx, total, sheet_name, **(meta_extra or {}))
    for group_val in df[group_col].replace("", pd.NA).dropna().unique():
        group_df = df[df[group_col] == group_val]
        if group_df.empty:
            continue
        total_rows = len(group_df)
        included = min(total_rows, max_rows)
        truncated = total_rows > max_rows
        lines = [f"Group: {group_val}"]
        for _, row in group_df.head(max_rows).iterrows():
            kv = " | ".join(
                f"{h}: {str(v).strip()}"
                for h, v in zip(headers, row)
                if str(v).strip() and h != group_col
            )
            if kv:
                lines.append(kv)
        if truncated:
            lines.append(f"... ({total_rows - max_rows} more row(s) omitted)")
            log.warning(
                "    Sheet '%s' group %r: summary truncated to %d of %d rows",
                sheet_name,
                group_val,
                max_rows,
                total_rows,
            )
        body = f"[Source: {name} | Sheet: {sheet_name}]\n" + "\n".join(lines)
        chunk_text = f"{inline_ctx}\n{body}"
        chunk_meta: dict = {
            **meta,
            "chunk_kind": "group_summary",
            "group_label": str(group_val),
            "rerank_text": body[:_RERANK_TEXT_MAX_CHARS],
        }
        if truncated:
            chunk_meta["truncated"] = True
            chunk_meta["rows_total"] = total_rows
            chunk_meta["rows_included"] = included
        yield chunk_text, chunk_meta


def _yield_shape_specific_chunks(
    emit_shape: ShapeReport,
    *,
    name: str,
    sheet_name: str,
    headers: list[str],
    df: pd.DataFrame,
    ext: str,
    sheet_idx: int,
    total: int,
    inline_ctx: str,
    meta_extra: dict,
    group_max_rows: int,
) -> Generator[tuple[str, dict], None, None]:
    if emit_shape.shape_type == SheetShapeType.TRANSPOSED:
        yield from yield_column_slice_chunks(
            name,
            sheet_name,
            headers,
            df,
            emit_shape.value_columns,
            ext=ext,
            sheet_idx=sheet_idx,
            total=total,
            inline_ctx=inline_ctx,
            meta_extra=meta_extra,
        )
    if emit_shape.shape_type == SheetShapeType.PIVOT_GROUP and emit_shape.group_columns:
        yield from yield_group_summary_chunks(
            name,
            sheet_name,
            headers,
            df,
            emit_shape.group_columns[0],
            ext=ext,
            sheet_idx=sheet_idx,
            total=total,
            inline_ctx=inline_ctx,
            max_rows=group_max_rows,
            meta_extra=meta_extra,
        )


def _drop_stats_note(stats: NormalizeStats) -> str:
    drop_parts: list[str] = []
    if stats.preamble_rows_emitted:
        drop_parts.append(f"{stats.preamble_rows_emitted} preamble")
    if stats.section_labels_emitted:
        drop_parts.append(f"{stats.section_labels_emitted} section-label")
    if stats.rows_dropped_above_header:
        drop_parts.append(f"{stats.rows_dropped_above_header} above-header")
    if stats.rows_dropped_single_value:
        drop_parts.append(f"{stats.rows_dropped_single_value} single-value")
    if stats.rows_dropped_min_chars:
        drop_parts.append(f"{stats.rows_dropped_min_chars} under-min-chars")
    return f" ({', '.join(drop_parts)} emitted/dropped)" if drop_parts else ""


def _log_sheet_chunks(
    sheet_name: str,
    row_count: int,
    shape: ShapeReport,
    emit_shape: ShapeReport,
    stats: NormalizeStats,
) -> None:
    drop_note = _drop_stats_note(stats)
    table_note = f", table={emit_shape.shape_type.value}" if shape.table_shape else ""
    log.info(
        f"    Sheet '{sheet_name}': {row_count} chunks + summary "
        f"[shape={shape.shape_type.value}{table_note}]"
        f"{drop_note}",
    )


def yield_single_sheet_chunks(
    name: str,
    ext: str,
    sheet_name: str,
    raw_df: pd.DataFrame,
    sheet_idx: int,
    total: int,
    *,
    source_encoding: str | None,
    per_sheet_meta: dict,
) -> Generator[tuple[str, dict], None, None]:
    stats = NormalizeStats()
    sheet_cfg = resolve_sheet_config(name, sheet_name)
    excel_table_name = per_sheet_meta.get("excel_table_name")
    meta_extra = {
        k: v for k, v in {
            "source_encoding": source_encoding,
            "excel_table_name": excel_table_name,
        }.items() if v
    }
    shape = resolve_emit_shape(raw_df, sheet_cfg=sheet_cfg)
    emit_shape = effective_chunk_shape(shape)
    preamble, working_df, zone_offset = _extract_preamble_and_table(
        raw_df, shape, emit_shape, stats, sheet_name,
    )
    df = _normalize_sheet_dataframe(working_df, emit_shape, zone_offset, stats)
    if df.empty and not preamble:
        log.info("    Sheet '%s': empty after normalize, skipped.", sheet_name)
        return
    headers = df.columns.tolist()
    anchor_header = resolve_anchor_header(
        headers,
        anchor_column=sheet_cfg.anchor_column,
        anchor_column_index=sheet_cfg.anchor_column_index,
        df=df,
    )
    inline_ctx = one_line_sheet_context(name, sheet_name)
    meta = meta_base(
        name,
        ext,
        sheet_idx,
        total,
        sheet_name,
        source_encoding=source_encoding,
        excel_table_name=str(excel_table_name) if excel_table_name else None,
    )
    yield from _yield_table_summary(name, sheet_name, headers, df, meta)
    yield from yield_preamble_chunks(
        name=name,
        sheet_name=sheet_name,
        preamble_lines=preamble,
        inline_ctx=inline_ctx,
        meta_base=meta,
    )
    omit_empty = emit_shape.shape_type == SheetShapeType.MATRIX
    category_column = None
    if emit_shape.shape_type in (SheetShapeType.FLAT, SheetShapeType.MATRIX):
        category_column = detect_category_column(headers, df)
    row_ctx = RowChunkContext(
        name=name,
        sheet_name=sheet_name,
        headers=headers,
        ext=ext,
        sheet_idx=sheet_idx,
        total=total,
        anchor_header=anchor_header,
        inline_ctx=inline_ctx,
        omit_empty=omit_empty,
        group_columns=emit_shape.group_columns,
        category_column=category_column,
        source_row_base=stats.source_row_base,
        stats=stats,
        meta_extra=meta_extra,
    )
    row_count = 0
    for chunk_text, row_meta in yield_row_chunks(row_ctx, df):
        yield chunk_text, row_meta
        row_count += 1
    group_max_rows = sheet_cfg.group_summary_max_rows or 20
    for chunk_text, extra_meta in _yield_shape_specific_chunks(
        emit_shape,
        name=name,
        sheet_name=sheet_name,
        headers=headers,
        df=df,
        ext=ext,
        sheet_idx=sheet_idx,
        total=total,
        inline_ctx=inline_ctx,
        meta_extra=meta_extra,
        group_max_rows=group_max_rows,
    ):
        yield chunk_text, extra_meta
        row_count += 1
    _log_sheet_chunks(sheet_name, row_count, shape, emit_shape, stats)
