"""
parse_files.py
--------------
Document parsing for the RFP Knowledge Base ingestor.

Parsing paths:

  TABULAR  (.csv, .xlsx, .xls — default for Excel)
    Per sheet: P1 summary chunk + P0 key-value row chunks (self-contained for BGE).
    Optional legacy Excel modes via INGEST_EXCEL_MARKDOWN_MODE=pandas_gfm|markitdown.

  PROSE  (.pdf, .docx, .pptx, .txt, .md, .html, .xml)
    Uses MarkItDown. Yields one chunk per page/slide/section break.

Supported formats: PDF, DOCX, XLSX, XLS, PPTX, TXT, CSV, HTML, MD, XML
"""

import os
import re
import warnings
from io import BytesIO
from pathlib import Path
from typing import Generator

import pandas as pd
from markitdown import MarkItDown

from local_rag.runtime_config.access import active_rag_config
from local_rag.logger import log

_md_converter = MarkItDown()

# Tabular ingest caps — sized for BGE ~512-token embed/rerank (~3–4 chars/token).
_ROW_CELL_MAX_CHARS = 1000
_ROW_TEXT_MAX_CHARS = 2000
_RERANK_TEXT_MAX_CHARS = 1800
_RERANK_QUESTION_MAX_CHARS = 600
_RERANK_ANSWER_MAX_CHARS = 1000
_RERANK_FALLBACK_CELL_MAX_CHARS = 400
_EMPTY_CELL_VALUES = frozenset({"", "nan", "None", "NaN"})

EXT_XLSX = ".xlsx"

SUPPORTED_EXTENSIONS = {
    ".pdf", ".docx", ".doc", EXT_XLSX, ".xls",
    ".pptx", ".ppt", ".txt", ".csv", ".md",
    ".html", ".htm", ".xml",
}

_TABULAR_EXTENSIONS = {".csv", EXT_XLSX, ".xls"}
_EXCEL_EXTENSIONS = {EXT_XLSX, ".xls"}


# ── Tabular helpers ────────────────────────────────────────────────────────────

def _clean_headers(raw_columns) -> list[str]:
    """Sanitize pandas column names (unnamed / NaN → Column_N)."""
    cleaned = []
    for i, col in enumerate(raw_columns):
        s = str(col).strip()
        if s.lower().startswith("unnamed:") or s in ("nan", "None", ""):
            cleaned.append(f"Column_{i + 1}")
        else:
            cleaned.append(s)
    return cleaned


def _friendly_column_names(headers: list[str]) -> list[str]:
    """Map pandas .1 / .2 suffix columns to Question / Answer when unambiguous."""
    out = headers.copy()
    q_idxs = [i for i, h in enumerate(headers) if re.search(r"\.1$", h)]
    a_idxs = [i for i, h in enumerate(headers) if re.search(r"\.2$", h)]
    if len(q_idxs) == 1:
        out[q_idxs[0]] = "Question"
    if len(a_idxs) == 1:
        out[a_idxs[0]] = "Answer"
    return out


def _dedupe_column_names(headers: list[str]) -> list[str]:
    """Ensure unique labels so ``df[col]`` is always a Series (Excel duplicate headers)."""
    seen: dict[str, int] = {}
    unique: list[str] = []
    for name in headers:
        if name not in seen:
            seen[name] = 1
            unique.append(name)
            continue
        seen[name] += 1
        unique.append(f"{name}__{seen[name]}")
    return unique


def _looks_numeric_cell(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    try:
        float(text.replace(",", ""))
        return True
    except ValueError:
        return False


def _score_header_candidate_row(row: pd.Series) -> int:
    labels: list[str] = []
    string_like = 0
    for value in row:
        text = str(value).strip()
        if text in _EMPTY_CELL_VALUES:
            continue
        labels.append(text)
        if not _looks_numeric_cell(text):
            string_like += 1
    distinct = len(set(labels))
    if distinct < 2:
        return 0
    return distinct * 10 + string_like + len(labels)


def _find_true_header_row_index(df: pd.DataFrame, max_scan: int = 10) -> int | None:
    """Pick the row most likely to be column headers (skips legal boilerplate above tables)."""
    if df.empty:
        return None
    best_idx: int | None = None
    best_score = 0
    for i in range(min(max_scan, len(df))):
        score = _score_header_candidate_row(df.iloc[i])
        if score > best_score:
            best_score = score
            best_idx = i
    if best_idx is None or best_score < 20:
        return None
    return best_idx


def _apply_true_header_row(df: pd.DataFrame) -> pd.DataFrame:
    """Promote the best header row in the first N lines, then drop rows above it."""
    header_idx = _find_true_header_row_index(df)
    cols = [str(c) for c in df.columns]
    generic_cols = bool(cols) and all(c.startswith("Column_") for c in cols)
    if header_idx is None:
        return _promote_header_row_if_generic(df)
    if header_idx == 0 and not generic_cols:
        return df
    header_cells = df.iloc[header_idx]
    new_headers: list[str] = []
    for i, value in enumerate(header_cells):
        label = str(value).strip()
        if label in _EMPTY_CELL_VALUES:
            new_headers.append(f"Column_{i + 1}")
        else:
            new_headers.append(label)
    if sum(1 for h in new_headers if not h.startswith("Column_")) < 2:
        return _promote_header_row_if_generic(df)
    body = df.iloc[header_idx + 1 :].copy()
    body.columns = _dedupe_column_names(
        _friendly_column_names(_clean_headers(new_headers)),
    )
    return body.reset_index(drop=True)


def _promote_header_row_if_generic(df: pd.DataFrame) -> pd.DataFrame:
    """When pandas produced Column_1..N, use first row as headers if it looks like labels."""
    cols = [str(c) for c in df.columns]
    if not cols or not all(c.startswith("Column_") for c in cols):
        return df
    if df.empty:
        return df
    first = df.iloc[0]
    new_headers: list[str] = []
    for i, v in enumerate(first):
        label = str(v).strip()
        if label in _EMPTY_CELL_VALUES:
            new_headers.append(f"Column_{i + 1}")
        else:
            new_headers.append(label)
    if sum(1 for h in new_headers if not h.startswith("Column_")) < 2:
        return df
    df = df.copy()
    df.columns = _dedupe_column_names(
        _friendly_column_names(_clean_headers(new_headers)),
    )
    return df.iloc[1:].reset_index(drop=True)


def _normalize_tabular_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Shared cleaning for CSV and Excel before P0/P1 chunk generation."""
    df = df.copy()
    df = _apply_true_header_row(df)
    df.columns = _dedupe_column_names(
        _friendly_column_names(_clean_headers(df.columns)),
    )
    df = df.replace("", pd.NA)
    df = df.dropna(how="all")
    df = df.dropna(axis=1, how="all")
    df = df.fillna("")
    def _row_has_single_distinct_value(row: pd.Series) -> bool:
        distinct = {str(v).strip() for v in row if str(v).strip()}
        return len(distinct) <= 1

    df = df[~df.apply(_row_has_single_distinct_value, axis=1)]
    return df


def _normalize_tabular_dataframe_for_md(df: pd.DataFrame) -> pd.DataFrame:
    """Legacy alias for pandas_gfm Excel path."""
    return _normalize_tabular_dataframe(df)


def _resolve_anchor_header(headers: list[str]) -> str | None:
    """Pick anchor column by configured name or index fallback."""
    ingest_cfg = active_rag_config().ingest
    anchor_name = (ingest_cfg.anchor_column or "").strip()
    if anchor_name and anchor_name in headers:
        return anchor_name
    idx = ingest_cfg.anchor_column_index
    if isinstance(idx, int) and 0 <= idx < len(headers):
        return headers[idx]
    return headers[0] if headers else None


def _cell_is_empty(value: object) -> bool:
    return str(value).strip() in _EMPTY_CELL_VALUES


def _truncate_chars(text: str, max_chars: int) -> tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    return text[:max_chars] + "...", True


def _make_sheet_summary(filename: str, sheet_name: str,
                        headers: list[str], df: pd.DataFrame) -> str:
    """P1 — sheet-level summary chunk."""
    col_str = " | ".join(headers)
    row_count = len(df)
    lines = [
        f"[Source: {filename} | Sheet: {sheet_name}]",
        f"Sheet '{sheet_name}' contains {row_count} data rows.",
        f"Columns: {col_str}.",
    ]
    value_hints = []
    for col in headers:
        if col not in df.columns:
            continue
        col_data = df[col]
        if isinstance(col_data, pd.DataFrame):
            col_data = col_data.iloc[:, 0]
        unique_vals = col_data.replace("", pd.NA).dropna().unique()
        if 2 <= len(unique_vals) <= 12:
            sample = ", ".join(str(v) for v in sorted(unique_vals)[:8])
            value_hints.append(f"{col}: [{sample}]")
    if value_hints:
        lines.append("Value ranges — " + " | ".join(value_hints) + ".")
    for _, row in df.iterrows():
        pairs = [
            f"{h}: {str(v).strip()}"
            for h, v in zip(headers, row)
            if not _cell_is_empty(v)
        ]
        if len(pairs) >= 2:
            lines.append("Example row: " + " | ".join(pairs[:8]))
            break
    return "\n".join(lines)


def _one_line_sheet_context(filename: str, sheet_name: str) -> str:
    return f"Context: {filename} | Sheet: {sheet_name}"


_ANSWER_COL_PATTERNS = frozenset(("response", "answer", "reply", "vendor", "comment"))


def _find_answer_col(headers: list[str], anchor_header: str | None) -> str | None:
    """Return the first header whose name contains a known answer/response keyword."""
    for h in headers:
        if anchor_header and h == anchor_header:
            continue
        if any(p in h.lower() for p in _ANSWER_COL_PATTERNS):
            return h
    return None


def _find_question_col(
    headers: list[str], anchor_header: str | None, answer_col: str | None
) -> str | None:
    """Return the first non-anchor, non-answer column — treated as the question/requirement."""
    for h in headers:
        if anchor_header and h == anchor_header:
            continue
        if answer_col and h == answer_col:
            continue
        if h.strip():
            return h
    return None


def _append_anchor_id_line(
    lines: list[str],
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None,
) -> None:
    if not anchor_header or anchor_header not in headers:
        return
    anchor_val = str(row[anchor_header]).strip()
    if not _cell_is_empty(anchor_val):
        lines.append(f"ID: {anchor_val}")


def _append_qa_lines(
    lines: list[str],
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None,
) -> bool:
    a_col = _find_answer_col(headers, anchor_header)
    q_col = _find_question_col(headers, anchor_header, a_col)
    found_qa = False
    if a_col:
        a_val = str(row[a_col]).strip()
        if not _cell_is_empty(a_val):
            a_val, _ = _truncate_chars(a_val, _RERANK_ANSWER_MAX_CHARS)
            lines.append(f"Answer: {a_val}")
            found_qa = True
    if q_col:
        q_val = str(row[q_col]).strip()
        if not _cell_is_empty(q_val):
            q_val, _ = _truncate_chars(q_val, _RERANK_QUESTION_MAX_CHARS)
            lines.append(f"Question: {q_val}")
            found_qa = True
    return found_qa


def _append_fallback_kv_lines(
    lines: list[str],
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None,
) -> None:
    for h, v in zip(headers, row):
        if anchor_header and h == anchor_header:
            continue
        v_str = str(v).strip()
        if _cell_is_empty(v_str) or not h.strip():
            continue
        v_str, _ = _truncate_chars(v_str, _RERANK_FALLBACK_CELL_MAX_CHARS)
        lines.append(f"{h}: {v_str}")


def _row_to_rerank_text(
    sheet_name: str,
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None = None,
) -> str:
    """Compact passage for cross-encoder (512-token joint limit with query)."""
    lines: list[str] = [f"Sheet: {sheet_name}"]
    _append_anchor_id_line(lines, headers, row, anchor_header)
    if not _append_qa_lines(lines, headers, row, anchor_header):
        _append_fallback_kv_lines(lines, headers, row, anchor_header)
    text = "\n".join(lines)
    text, _ = _truncate_chars(text, _RERANK_TEXT_MAX_CHARS)
    return text


def _anchor_value_from_row(
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None,
) -> str:
    if not anchor_header or anchor_header not in headers:
        return ""
    raw_anchor = str(row[anchor_header]).strip()
    if _cell_is_empty(raw_anchor):
        return ""
    return raw_anchor


def _collect_row_kv_pairs(
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None,
) -> tuple[list[str], bool]:
    pairs: list[str] = []
    truncated = False
    for h, v in zip(headers, row):
        if anchor_header and h == anchor_header:
            continue
        v_str = str(v).strip()
        if _cell_is_empty(v_str) or not h.strip():
            continue
        v_str, cell_truncated = _truncate_chars(v_str, _ROW_CELL_MAX_CHARS)
        truncated = truncated or cell_truncated
        pairs.append(f"{h}: {v_str}")
    return pairs, truncated


def _embed_body_from_qa(
    filename: str,
    sheet_name: str,
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None,
    qa: str,
) -> tuple[str, bool]:
    lines = [f"[Source: {filename} | Sheet: {sheet_name}]"]
    anchor_val = _anchor_value_from_row(headers, row, anchor_header)
    if anchor_val:
        lines.append(f"[Anchor: {anchor_val}]")
    lines.append(qa)
    body = "\n".join(lines)
    body, truncated = _truncate_chars(body, _ROW_TEXT_MAX_CHARS)
    return body, truncated


def _row_to_embed_body(
    filename: str,
    sheet_name: str,
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None = None,
) -> tuple[str, bool]:
    """P0 index body: Question/Answer lines when detected, else KV fallback."""
    qa = _row_to_rerank_text(sheet_name, headers, row, anchor_header=anchor_header)
    if "Answer:" in qa:
        return _embed_body_from_qa(filename, sheet_name, headers, row, anchor_header, qa)
    return _row_to_text(filename, sheet_name, headers, row, anchor_header=anchor_header)


def _row_to_text(
    filename: str,
    sheet_name: str,
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None = None,
) -> tuple[str, bool]:
    """KV row chunk (fallback when Question/Answer columns are not detected)."""
    anchor_value = _anchor_value_from_row(headers, row, anchor_header)
    pairs, truncated = _collect_row_kv_pairs(headers, row, anchor_header)
    if not pairs and not anchor_value:
        return "", False
    body = " | ".join(pairs)
    body, row_truncated = _truncate_chars(body, _ROW_TEXT_MAX_CHARS)
    truncated = truncated or row_truncated
    if anchor_value:
        body = f"[Anchor: {anchor_value}] | {body}" if body else f"[Anchor: {anchor_value}]"
    return f"[Source: {filename} | Sheet: {sheet_name}]\n{body}", truncated


def _yield_sheet_row_chunks(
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
) -> Generator[tuple[str, dict], None, None]:
    doc_type = ext.lstrip(".")
    meta_base = {
        "source": name,
        "type": doc_type,
        "page": sheet_idx,
        "total": total,
    }
    for _, row in df.iterrows():
        row_text, was_truncated = _row_to_embed_body(
            name, sheet_name, headers, row, anchor_header=anchor_header,
        )
        if len(row_text.strip()) < 20:
            continue
        chunk_text = f"{inline_ctx}\n{row_text}"
        rerank_text = _row_to_rerank_text(
            sheet_name, headers, row, anchor_header=anchor_header,
        )
        row_meta = {
            **meta_base,
            "chunk_kind": "row",
            "rerank_text": rerank_text,
        }
        if was_truncated:
            row_meta["truncated"] = True
        yield chunk_text, row_meta


def _yield_sheet_chunks(
    name: str,
    ext: str,
    sheets: dict[str, pd.DataFrame],
) -> Generator[tuple[str, dict], None, None]:
    """Emit P1 summary + P0 row chunks for all sheets (CSV and Excel tabular)."""
    if not sheets:
        log.warning(f"  [WARN] No readable sheets found in {name}")
        return
    total = len(sheets)
    doc_type = ext.lstrip(".")
    for sheet_idx, (sheet_name, raw_df) in enumerate(sheets.items(), start=1):
        df = _normalize_tabular_dataframe(raw_df)
        if df.empty:
            log.info(f"    Sheet '{sheet_name}': empty after normalize, skipped.")
            continue
        headers = df.columns.tolist()
        anchor_header = _resolve_anchor_header(headers)
        summary = _make_sheet_summary(name, sheet_name, headers, df)
        inline_ctx = _one_line_sheet_context(name, sheet_name)
        meta_base = {
            "source": name,
            "type": doc_type,
            "page": sheet_idx,
            "total": total,
        }
        summary_rerank = summary if len(summary) <= _RERANK_TEXT_MAX_CHARS else summary[:_RERANK_TEXT_MAX_CHARS] + "..."
        yield summary, {**meta_base, "chunk_kind": "summary", "rerank_text": summary_rerank}
        row_count = 0
        for chunk_text, row_meta in _yield_sheet_row_chunks(
            name,
            sheet_name,
            headers,
            df,
            ext=ext,
            sheet_idx=sheet_idx,
            total=total,
            anchor_header=anchor_header,
            inline_ctx=inline_ctx,
        ):
            yield chunk_text, row_meta
            row_count += 1
        log.info(f"    Sheet '{sheet_name}': {row_count} row chunks + 1 summary")


def _read_xlsx_frames_flatten_merges(filepath: str) -> dict[str, pd.DataFrame]:
    from openpyxl import load_workbook
    wb = load_workbook(filepath, data_only=True)
    for ws in wb.worksheets:
        for mr in tuple(ws.merged_cells.ranges):
            val = ws.cell(row=mr.min_row, column=mr.min_col).value
            rng = str(mr)
            ws.unmerge_cells(rng)
            for row in range(mr.min_row, mr.max_row + 1):
                for col in range(mr.min_col, mr.max_col + 1):
                    ws.cell(row=row, column=col).value = val
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    xl = pd.ExcelFile(buf)
    out: dict[str, pd.DataFrame] = {}
    for sname in xl.sheet_names:
        out[sname] = pd.read_excel(
            xl, sheet_name=sname, dtype=str, keep_default_na=False,
        )
    return out


def _load_excel_sheet_frames(filepath: str, ext: str) -> dict[str, pd.DataFrame] | None:
    from local_rag.runtime_config.access import active_rag_config

    ingest_cfg = active_rag_config().ingest
    flatten = ingest_cfg.excel_flatten_merges and ext == EXT_XLSX
    try:
        if ext == EXT_XLSX and flatten:
            return _read_xlsx_frames_flatten_merges(filepath)
        xl = pd.ExcelFile(filepath)
        out: dict[str, pd.DataFrame] = {}
        for sname in xl.sheet_names:
            out[sname] = pd.read_excel(
                xl, sheet_name=sname, dtype=str, keep_default_na=False,
            )
        return out
    except Exception as e:
        log.error(f"  [ERROR] Could not read Excel {os.path.basename(filepath)}: {e}")
        return None


def _warn_legacy_excel_mode(mode: str) -> None:
    warnings.warn(
        f"INGEST_EXCEL_MARKDOWN_MODE={mode!r} is deprecated for retrieval; "
        "use tabular (default) for row-level key-value chunks. "
        "Re-ingest after switching.",
        DeprecationWarning,
        stacklevel=3,
    )


def _parse_excel_pandas_gfm(filepath: str) -> Generator[tuple[str, dict], None, None]:
    _warn_legacy_excel_mode("pandas_gfm")
    name = os.path.basename(filepath)
    ext = Path(filepath).suffix.lower()
    sheets = _load_excel_sheet_frames(filepath, ext)
    if sheets is None:
        return
    parts: list[str] = []
    for sheet_name, df in sheets.items():
        df = _normalize_tabular_dataframe_for_md(df)
        if df.empty:
            log.info(f"    Sheet '{sheet_name}': empty after normalize, skipped.")
            continue
        try:
            table_md = df.to_markdown(index=False, tablefmt="github")
        except ImportError as err:
            log.error(f"  [ERROR] Excel GFM tables require tabulate: {err}")
            return
        parts.append(f"## {sheet_name}\n{table_md}")
    if not parts:
        log.warning(f"  [WARN] No sheet content in {name}")
        return
    full_md = "\n\n".join(parts)
    sections = [s.strip() for s in full_md.split("\n---\n") if s.strip()]
    if not sections:
        sections = [full_md]
    total = len(sections)
    for idx, section in enumerate(sections, start=1):
        if len(section) < 40:
            continue
        yield section, {
            "source": name,
            "type": ext.lstrip("."),
            "page": idx,
            "total": total,
        }


def _parse_excel_legacy(filepath: str) -> Generator[tuple[str, dict], None, None]:
    from local_rag.runtime_config.access import active_rag_config

    mode = active_rag_config().ingest.excel_markdown_mode
    if mode == "markitdown":
        _warn_legacy_excel_mode("markitdown")
        yield from _parse_prose(filepath)
        return
    yield from _parse_excel_pandas_gfm(filepath)


def _parse_tabular(filepath: str) -> Generator[tuple[str, dict], None, None]:
    """Tabular path: CSV and Excel (default tabular KV)."""
    from local_rag.runtime_config.access import active_rag_config

    name = os.path.basename(filepath)
    ext = Path(filepath).suffix.lower()
    if ext in _EXCEL_EXTENSIONS:
        mode = active_rag_config().ingest.excel_markdown_mode
        if mode in ("pandas_gfm", "markitdown"):
            yield from _parse_excel_legacy(filepath)
            return
        sheets = _load_excel_sheet_frames(filepath, ext)
        if sheets is None:
            return
        yield from _yield_sheet_chunks(name, ext, sheets)
        return
    try:
        df = pd.read_csv(filepath, dtype=str, keep_default_na=False)
        sheets = {"Sheet1": df}
    except Exception as e:
        log.error(f"  [ERROR] Could not read CSV {name}: {e}")
        return
    yield from _yield_sheet_chunks(name, ext, sheets)


# ── PDF (optional table extraction) ───────────────────────────────────────────

def _pdf_table_mode() -> str:
    return str(active_rag_config().ingest.pdf_table_mode or "auto").strip().lower()


def _pdf_page_table_sheets(page, page_num: int) -> list[tuple[str, pd.DataFrame]]:
    sheets: list[tuple[str, pd.DataFrame]] = []
    for table_idx, table in enumerate(page.extract_tables() or [], start=1):
        if not table or len(table) < 2:
            continue
        headers = [str(c or "").strip() or f"Column_{i + 1}" for i, c in enumerate(table[0])]
        rows = table[1:]
        if not rows:
            continue
        df = pd.DataFrame(rows, columns=headers)
        sheets.append((f"Page {page_num} Table {table_idx}", df))
    return sheets


def _yield_pdf_prose_sections(name: str, prose_parts: list[str]) -> Generator[tuple[str, dict], None, None]:
    total = len(prose_parts)
    for idx, section in enumerate(prose_parts, start=1):
        yield section, {
            "source": name,
            "type": "pdf",
            "page": idx,
            "total": total,
        }


def _parse_pdf(filepath: str) -> Generator[tuple[str, dict], None, None]:
    """PDF: extract tables via pdfplumber when available; remaining text as prose sections."""
    mode = _pdf_table_mode()
    if mode == "markitdown_only":
        yield from _parse_prose(filepath)
        return
    try:
        import pdfplumber
    except ImportError:
        log.warning(
            "  pdfplumber not installed — falling back to MarkItDown for PDF. "
            "Install pdfplumber or set INGEST_PDF_TABLE_MODE=markitdown_only."
        )
        yield from _parse_prose(filepath)
        return
    name = os.path.basename(filepath)
    ext = ".pdf"
    table_count = 0
    prose_parts: list[str] = []
    try:
        with pdfplumber.open(filepath) as pdf:
            for page_num, page in enumerate(pdf.pages, start=1):
                for sheet_label, df in _pdf_page_table_sheets(page, page_num):
                    yield from _yield_sheet_chunks(name, ext, {sheet_label: df})
                    table_count += 1
                page_text = (page.extract_text() or "").strip()
                if page_text and len(page_text) >= 40:
                    prose_parts.append(page_text)
    except Exception as exc:
        log.error(f"  [ERROR] pdfplumber failed on {name}: {exc}")
        yield from _parse_prose(filepath)
        return
    if table_count:
        log.info(f"    PDF {name}: {table_count} table(s) via pdfplumber")
    if prose_parts:
        yield from _yield_pdf_prose_sections(name, prose_parts)
    elif table_count == 0:
        yield from _parse_prose(filepath)


# ── Prose path (MarkItDown) ────────────────────────────────────────────────────

def _parse_prose(filepath: str) -> Generator[tuple[str, dict], None, None]:
    """Prose ingestion for PDF, DOCX, PPTX, TXT, HTML, XML, MD."""
    name = os.path.basename(filepath)
    ext = Path(filepath).suffix.lower()
    try:
        result = _md_converter.convert(filepath)
        text = (result.text_content or "").strip()
    except Exception as e:
        log.error(f"  [ERROR] MarkItDown failed on {name}: {e}")
        return
    if not text:
        log.warning(f"  [WARN] No text extracted from: {name}")
        return
    sections = [s.strip() for s in text.split("\n---\n") if s.strip()]
    if ext == ".pdf" and len(sections) <= 1:
        page_splits = [s.strip() for s in text.split("\f") if s.strip()]
        if len(page_splits) > 1:
            sections = page_splits
    if not sections:
        sections = [text]
    for idx, section in enumerate(sections, start=1):
        if len(section) < 40:
            continue
        yield section, {
            "source": name,
            "type": ext.lstrip("."),
            "page": idx,
            "total": len(sections),
        }


# ── Public interface ───────────────────────────────────────────────────────────

def parse_file(filepath: str) -> Generator[tuple[str, dict], None, None]:
    """
    Parse any supported document and yield (text, metadata) tuples.

    Dispatches via ``@register_parser`` plugins (see ``ingest.parsers.builtin``).
    Tabular (.csv, .xlsx, .xls) yields P1 summary + P0 row chunks by default.
    Legacy Excel markdown modes: INGEST_EXCEL_MARKDOWN_MODE=pandas_gfm|markitdown.
    """
    from local_rag.ingest.parsers.dispatch import parse_via_registry

    yield from parse_via_registry(filepath)


def iter_knowledge_base(kb_dir: str) -> Generator[tuple[str, dict], None, None]:
    """Walk the knowledge_base directory and yield all parsed (text, metadata) pairs."""
    kb_path = Path(kb_dir)
    all_files = [
        f for f in kb_path.rglob("*")
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    log.info(f"Found {len(all_files)} supported file(s) in {kb_dir}")
    for f in all_files:
        log.info(f"  Parsing: {f.name}")
        try:
            yield from parse_file(str(f))
        except Exception as e:
            log.error(f"  [ERROR] Failed on {f.name}: {e}")
