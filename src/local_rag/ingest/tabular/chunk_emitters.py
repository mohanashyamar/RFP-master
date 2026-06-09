"""Emit P1 summary and P0 row chunks for tabular sheets."""

from __future__ import annotations

from typing import Generator

import pandas as pd

from local_rag.ingest.tabular.chunk_emitters_preamble import yield_preamble_chunks
from local_rag.ingest.tabular.constants import (
    _ABSENT_IN_MAX_COLUMNS,
    _RERANK_TEXT_MAX_CHARS,
    _ROW_MIN_EMBED_CHARS,
)
from local_rag.ingest.tabular.normalize import (
    extract_flat_preamble,
    is_section_label_row,
    normalize_tabular_dataframe,
    propagate_group_label_column,
    split_two_zone_sheet,
)
from local_rag.ingest.tabular.shape_detect import detect_category_column, group_label_for_row
from local_rag.ingest.tabular.shape_routing import effective_chunk_shape, resolve_emit_shape
from local_rag.ingest.tabular.tabular_config import resolve_sheet_config
from local_rag.ingest.tabular.text_format import (
    make_sheet_summary,
    one_line_sheet_context,
    resolve_anchor_header,
    row_to_embed_body,
    row_to_rerank_text,
)
from local_rag.ingest.tabular.types import NormalizeStats, SheetShapeType
from local_rag.logger import log


def _meta_base(
    name: str,
    ext: str,
    sheet_idx: int,
    total: int,
    sheet_name: str,
    *,
    source_encoding: str | None = None,
    excel_table_name: str | None = None,
) -> dict:
    meta: dict = {
        "source": name,
        "type": ext.lstrip("."),
        "page": sheet_idx,
        "total": total,
        "sheet_name": sheet_name,
    }
    if source_encoding:
        meta["source_encoding"] = source_encoding
    if excel_table_name:
        meta["excel_table_name"] = excel_table_name
    return meta


def _yield_row_chunks(
    name: str,
    sheet_name: str,
    headers: list[str],
    df: pd.DataFrame,
    *,
    ext: str,
    sheet_idx: int,
    total: int,
    anchor_header: str | None,
    inline_ctx: str,
    omit_empty: bool = False,
    group_columns: tuple[str, ...] = (),
    category_column: str | None = None,
    source_row_base: int = 1,
    stats: NormalizeStats | None = None,
    meta_extra: dict | None = None,
) -> Generator[tuple[str, dict], None, None]:
    meta = _meta_base(name, ext, sheet_idx, total, sheet_name, **(meta_extra or {}))
    effective_groups = group_columns
    if not effective_groups and category_column:
        effective_groups = (category_column,)
    for row_index, (_, row) in enumerate(df.iterrows(), start=1):
        if is_section_label_row(row):
            label = next(str(v).strip() for v in row if str(v).strip())
            body = f"[Source: {name} | Sheet: {sheet_name}]\nSection: {label}"
            chunk_text = f"{inline_ctx}\n{body}"
            if len(chunk_text.strip()) < _ROW_MIN_EMBED_CHARS:
                if stats is not None:
                    stats.rows_dropped_min_chars += 1
                continue
            if stats is not None:
                stats.section_labels_emitted += 1
            yield chunk_text, {
                **meta,
                "chunk_kind": "section_label",
                "row_index": row_index,
                "source_row": source_row_base + row_index - 1,
                "section_id": f"{name}:{sheet_name}:{label[:40]}",
                "rerank_text": body[:_RERANK_TEXT_MAX_CHARS],
            }
            continue
        row_text, was_truncated, absent_in, truncated_fields, truncated_chars = row_to_embed_body(
            name, sheet_name, headers, row,
            anchor_header=anchor_header,
            omit_empty=omit_empty,
            df=df,
        )
        if len(row_text.strip()) < _ROW_MIN_EMBED_CHARS:
            if stats is not None:
                stats.rows_dropped_min_chars += 1
            continue
        chunk_text = f"{inline_ctx}\n{row_text}"
        rerank_text, rerank_fields, rerank_removed = row_to_rerank_text(
            sheet_name, headers, row, anchor_header=anchor_header, df=df,
        )
        row_meta: dict = {
            **meta,
            "chunk_kind": "row",
            "row_index": row_index,
            "source_row": source_row_base + row_index - 1,
            "rerank_text": rerank_text,
            "columns": ",".join(headers),
        }
        group_label = group_label_for_row(headers, row, effective_groups)
        if group_label:
            row_meta["group_label"] = group_label
        if was_truncated:
            row_meta["truncated"] = True
        all_fields = list(dict.fromkeys(truncated_fields + rerank_fields))
        if all_fields:
            row_meta["truncated_fields"] = ",".join(all_fields)
        total_removed = truncated_chars + rerank_removed
        if total_removed:
            row_meta["truncated_chars"] = total_removed
        if absent_in:
            truncated_absent = len(absent_in) > _ABSENT_IN_MAX_COLUMNS
            row_meta["absent_in"] = ",".join(absent_in[:_ABSENT_IN_MAX_COLUMNS])
            if truncated_absent:
                row_meta["absent_in_truncated"] = True
                row_meta["absent_in_count"] = len(absent_in)
                log.warning(
                    "    Sheet '%s' row %d: absent_in truncated to %d of %d columns",
                    sheet_name,
                    row_index,
                    _ABSENT_IN_MAX_COLUMNS,
                    len(absent_in),
                )
        yield chunk_text, row_meta


def _yield_column_slice_chunks(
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
    meta = _meta_base(name, ext, sheet_idx, total, sheet_name, **(meta_extra or {}))
    for col_index, col in enumerate(value_columns, start=1):
        if col not in df.columns:
            continue
        pairs: list[str] = []
        for _, row in df.iterrows():
            metric = str(row[label_col]).strip() if label_col in headers else ""
            val = str(row[col]).strip()
            if metric and val:
                pairs.append(f"{metric}: {val}")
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


def _yield_group_summary_chunks(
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
    meta = _meta_base(name, ext, sheet_idx, total, sheet_name, **(meta_extra or {}))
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
        log.warning(f"  [WARN] No readable sheets found in {name}")
        return
    total = len(sheets)
    sheet_meta = sheet_meta or {}
    for sheet_idx, (sheet_name, raw_df) in enumerate(sheets.items(), start=1):
        stats = NormalizeStats()
        sheet_cfg = resolve_sheet_config(name, sheet_name)
        per_sheet_meta = sheet_meta.get(sheet_name) or {}
        excel_table_name = per_sheet_meta.get("excel_table_name")
        meta_extra = {
            k: v for k, v in {
                "source_encoding": source_encoding,
                "excel_table_name": excel_table_name,
            }.items() if v
        }
        shape = resolve_emit_shape(raw_df, sheet_cfg=sheet_cfg)
        emit_shape = effective_chunk_shape(shape)
        working_df = raw_df
        preamble: list[str] = []
        zone_offset = 0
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
        else:
            flat_pre, working_df, pre_skip = extract_flat_preamble(raw_df)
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
        stats.source_row_base = zone_offset + 1
        matrix_mode = emit_shape.shape_type == SheetShapeType.MATRIX
        df = normalize_tabular_dataframe(
            working_df,
            matrix_mode=matrix_mode,
            stats=stats,
        )
        stats.source_row_base = zone_offset + stats.rows_dropped_above_header + 1
        group_cols = emit_shape.group_columns
        if group_cols:
            for col in group_cols:
                df = propagate_group_label_column(df, col)
        if df.empty and not preamble:
            log.info(f"    Sheet '{sheet_name}': empty after normalize, skipped.")
            continue
        headers = df.columns.tolist()
        anchor_header = resolve_anchor_header(
            headers,
            anchor_column=sheet_cfg.anchor_column,
            anchor_column_index=sheet_cfg.anchor_column_index,
            df=df,
        )
        inline_ctx = one_line_sheet_context(name, sheet_name)
        meta = _meta_base(
            name, ext, sheet_idx, total, sheet_name,
            source_encoding=source_encoding,
            excel_table_name=str(excel_table_name) if excel_table_name else None,
        )
        if not df.empty:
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
        yield from yield_preamble_chunks(
            name=name,
            ext=ext,
            sheet_name=sheet_name,
            sheet_idx=sheet_idx,
            total=total,
            preamble_lines=preamble,
            inline_ctx=inline_ctx,
            meta_base=meta,
        )
        omit_empty = emit_shape.shape_type == SheetShapeType.MATRIX
        category_column = None
        if emit_shape.shape_type in (SheetShapeType.FLAT, SheetShapeType.MATRIX):
            category_column = detect_category_column(headers, df)
        row_count = 0
        group_max_rows = sheet_cfg.group_summary_max_rows or 20
        for chunk_text, row_meta in _yield_row_chunks(
            name, sheet_name, headers, df,
            ext=ext, sheet_idx=sheet_idx, total=total,
            anchor_header=anchor_header, inline_ctx=inline_ctx,
            omit_empty=omit_empty,
            group_columns=group_cols,
            category_column=category_column,
            source_row_base=stats.source_row_base,
            stats=stats,
            meta_extra=meta_extra,
        ):
            yield chunk_text, row_meta
            row_count += 1
        if emit_shape.shape_type == SheetShapeType.TRANSPOSED:
            for chunk_text, col_meta in _yield_column_slice_chunks(
                name, sheet_name, headers, df, emit_shape.value_columns,
                ext=ext, sheet_idx=sheet_idx, total=total, inline_ctx=inline_ctx,
                meta_extra=meta_extra,
            ):
                yield chunk_text, col_meta
                row_count += 1
        if emit_shape.shape_type == SheetShapeType.PIVOT_GROUP and emit_shape.group_columns:
            for chunk_text, grp_meta in _yield_group_summary_chunks(
                name, sheet_name, headers, df, emit_shape.group_columns[0],
                ext=ext, sheet_idx=sheet_idx, total=total, inline_ctx=inline_ctx,
                max_rows=group_max_rows,
                meta_extra=meta_extra,
            ):
                yield chunk_text, grp_meta
                row_count += 1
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
        drop_note = f" ({', '.join(drop_parts)} emitted/dropped)" if drop_parts else ""
        log.info(
            f"    Sheet '{sheet_name}': {row_count} chunks + summary "
            f"[shape={shape.shape_type.value}"
            f"{f', table={emit_shape.shape_type.value}' if shape.table_shape else ''}]"
            f"{drop_note}",
        )
