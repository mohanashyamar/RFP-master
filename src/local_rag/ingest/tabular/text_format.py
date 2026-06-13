"""Row and sheet text formatting for tabular chunks."""

from __future__ import annotations

import json
import re

import pandas as pd

from local_rag.ingest.tabular.constants import (
    _ANSWER_COL_HINTS,
    _ANSWER_COL_PATTERNS,
    _EMPTY_CELL_VALUES,
    _PERIOD_HEADER_RE,
    _QUESTION_COL_HINTS,
    _RERANK_ANSWER_MAX_CHARS,
    _RERANK_FALLBACK_CELL_MAX_CHARS,
    _RERANK_QUESTION_MAX_CHARS,
    _RERANK_TEXT_MAX_CHARS,
    _ROW_CELL_MAX_CHARS,
    _ROW_TEXT_MAX_CHARS,
)


def cell_is_empty(value: object) -> bool:
    return str(value).strip() in _EMPTY_CELL_VALUES


def truncate_chars(
    text: str,
    max_chars: int,
    *,
    field: str = "",
) -> tuple[str, bool, list[str], int]:
    if len(text) <= max_chars:
        return text, False, [], 0
    removed = len(text) - max_chars
    fields = [field] if field else ["text"]
    return text[:max_chars] + "...", True, fields, removed


def _header_matches_hints(header: str, hints: frozenset[str]) -> bool:
    lower = header.lower()
    return any(hint in lower for hint in hints)


def _column_avg_len(df: pd.DataFrame, header: str) -> float:
    if header not in df.columns:
        return 0.0
    series = df[header].replace("", pd.NA).dropna().astype(str)
    if series.empty:
        return 0.0
    return float(series.str.len().mean())


def _score_answer_column(header: str, df: pd.DataFrame, anchor_header: str | None) -> float:
    if anchor_header and header == anchor_header:
        return -1.0
    score = 0.0
    if _header_matches_hints(header, _ANSWER_COL_HINTS):
        score += 8.0
    if any(pattern in header.lower() for pattern in _ANSWER_COL_PATTERNS):
        score += 6.0
    score += min(_column_avg_len(df, header) / 40.0, 4.0)
    return score


def _score_question_column(
    header: str,
    df: pd.DataFrame,
    anchor_header: str | None,
    answer_col: str | None,
) -> float:
    if anchor_header and header == anchor_header:
        return -1.0
    if answer_col and header == answer_col:
        return -1.0
    score = 0.0
    if _header_matches_hints(header, _QUESTION_COL_HINTS):
        score += 8.0
    avg_len = _column_avg_len(df, header)
    if 10 <= avg_len <= 120:
        score += 3.0
    elif avg_len > 120:
        score += 1.0
    return score


def find_answer_col(
    headers: list[str],
    anchor_header: str | None,
    df: pd.DataFrame | None = None,
) -> str | None:
    if df is not None and not df.empty:
        scored = [
            (header, _score_answer_column(header, df, anchor_header))
            for header in headers
        ]
        scored = [(h, s) for h, s in scored if s >= 0]
        if scored:
            best = max(scored, key=lambda item: item[1])
            if best[1] >= 6.0:
                return best[0]
    for h in headers:
        if anchor_header and h == anchor_header:
            continue
        if any(p in h.lower() for p in _ANSWER_COL_PATTERNS):
            return h
    return None


def _best_scored_question_col(
    headers: list[str],
    df: pd.DataFrame,
    anchor_header: str | None,
    answer_col: str | None,
) -> str | None:
    scored = [
        (header, _score_question_column(header, df, anchor_header, answer_col))
        for header in headers
    ]
    scored = [(h, s) for h, s in scored if s >= 0]
    if not scored:
        return None
    best = max(scored, key=lambda item: item[1])
    return best[0] if best[1] >= 3.0 else None


def _first_non_anchor_header(
    headers: list[str],
    anchor_header: str | None,
    answer_col: str | None,
) -> str | None:
    for h in headers:
        if anchor_header and h == anchor_header:
            continue
        if answer_col and h == answer_col:
            continue
        if h.strip():
            return h
    return None


def find_question_col(
    headers: list[str],
    anchor_header: str | None,
    answer_col: str | None,
    df: pd.DataFrame | None = None,
) -> str | None:
    if df is not None and not df.empty:
        scored = _best_scored_question_col(headers, df, anchor_header, answer_col)
        if scored is not None:
            return scored
    return _first_non_anchor_header(headers, anchor_header, answer_col)


def _looks_sequential_int_column(df: pd.DataFrame, header: str) -> bool:
    if header not in df.columns:
        return False
    values = df[header].replace("", pd.NA).dropna().astype(str).tolist()[:20]
    if len(values) < 3:
        return False
    try:
        nums = [float(v.replace(",", "")) for v in values]
    except ValueError:
        return False
    return all(nums[i] + 1 == nums[i + 1] for i in range(len(nums) - 1))


def detect_anchor_column(headers: list[str], df: pd.DataFrame) -> str | None:
    if not headers:
        return None
    best_header: str | None = None
    best_score = -1.0
    for header in headers:
        if _header_matches_hints(header, _QUESTION_COL_HINTS | _ANSWER_COL_HINTS):
            continue
        if _looks_sequential_int_column(df, header):
            continue
        series = df[header].replace("", pd.NA).dropna().astype(str)
        if series.empty:
            continue
        uniq_ratio = series.nunique() / len(series)
        avg_len = float(series.str.len().mean())
        score = uniq_ratio * 5.0
        if avg_len <= 24:
            score += 2.0
        if score > best_score:
            best_score = score
            best_header = header
    return best_header or headers[0]


def resolve_anchor_header(
    headers: list[str],
    *,
    anchor_column: str | None = None,
    anchor_column_index: int | None = None,
    df: pd.DataFrame | None = None,
) -> str | None:
    from local_rag.runtime_config.access import active_rag_config

    ingest_cfg = active_rag_config().ingest
    anchor_name = (anchor_column if anchor_column is not None else ingest_cfg.anchor_column or "").strip()
    if anchor_name and anchor_name in headers:
        return anchor_name
    idx = anchor_column_index if anchor_column_index is not None else ingest_cfg.anchor_column_index
    if isinstance(idx, int) and 0 <= idx < len(headers):
        explicit = headers[idx]
        if df is None or not _looks_sequential_int_column(df, explicit):
            return explicit
    if df is not None and not df.empty:
        return detect_anchor_column(headers, df)
    return headers[0] if headers else None


def anchor_value_from_row(
    headers: list[str], row: pd.Series, anchor_header: str | None,
) -> str:
    if not anchor_header or anchor_header not in headers:
        return ""
    raw_anchor = str(row[anchor_header]).strip()
    if cell_is_empty(raw_anchor):
        return ""
    return raw_anchor


def _append_anchor_id_line(
    lines: list[str], headers: list[str], row: pd.Series, anchor_header: str | None,
) -> None:
    if not anchor_header or anchor_header not in headers:
        return
    anchor_val = str(row[anchor_header]).strip()
    if not cell_is_empty(anchor_val):
        lines.append(f"ID: {anchor_val}")


def build_qa_lines(
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None,
    df: pd.DataFrame | None = None,
) -> tuple[list[str], bool]:
    lines: list[str] = []
    a_col = find_answer_col(headers, anchor_header, df)
    q_col = find_question_col(headers, anchor_header, a_col, df)
    found_qa = False
    if a_col:
        a_val = str(row[a_col]).strip()
        if not cell_is_empty(a_val):
            a_val, _, _, _ = truncate_chars(a_val, _RERANK_ANSWER_MAX_CHARS, field=f"cell:{a_col}")
            lines.append(f"Answer: {a_val}")
            found_qa = True
    if q_col:
        q_val = str(row[q_col]).strip()
        if not cell_is_empty(q_val):
            q_val, _, _, _ = truncate_chars(q_val, _RERANK_QUESTION_MAX_CHARS, field=f"cell:{q_col}")
            lines.append(f"Question: {q_val}")
            found_qa = True
    return lines, found_qa


def _append_fallback_row_lines(
    lines: list[str],
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None,
) -> tuple[list[str], int]:
    truncated_fields: list[str] = []
    truncated_chars = 0
    for h, v in zip(headers, row):
        if anchor_header and h == anchor_header:
            continue
        v_str = str(v).strip()
        if cell_is_empty(v_str) or not h.strip():
            continue
        v_str, cell_truncated, fields, removed = truncate_chars(
            v_str, _RERANK_FALLBACK_CELL_MAX_CHARS, field=f"cell:{h}",
        )
        if cell_truncated:
            truncated_fields.extend(fields)
            truncated_chars += removed
        lines.append(f"{h}: {v_str}")
    return truncated_fields, truncated_chars


def row_to_rerank_text(
    sheet_name: str,
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None = None,
    df: pd.DataFrame | None = None,
) -> tuple[str, list[str], int]:
    lines: list[str] = [f"Sheet: {sheet_name}"]
    truncated_fields: list[str] = []
    truncated_chars = 0
    _append_anchor_id_line(lines, headers, row, anchor_header)
    qa_lines, found_qa = build_qa_lines(headers, row, anchor_header, df)
    if found_qa:
        lines.extend(qa_lines)
    else:
        extra_fields, extra_chars = _append_fallback_row_lines(lines, headers, row, anchor_header)
        truncated_fields.extend(extra_fields)
        truncated_chars += extra_chars
    text = "\n".join(lines)
    text, row_truncated, fields, removed = truncate_chars(
        text, _RERANK_TEXT_MAX_CHARS, field="rerank_text",
    )
    if row_truncated:
        truncated_fields.extend(fields)
        truncated_chars += removed
    return text, truncated_fields, truncated_chars


def collect_row_kv_pairs(
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None,
    *,
    omit_empty: bool = False,
) -> tuple[list[str], bool, list[str], list[str], int]:
    pairs: list[str] = []
    absent_in: list[str] = []
    truncated = False
    truncated_fields: list[str] = []
    truncated_chars = 0
    for h, v in zip(headers, row):
        if anchor_header and h == anchor_header:
            continue
        v_str = str(v).strip()
        if cell_is_empty(v_str):
            if omit_empty and h.strip():
                absent_in.append(h)
            continue
        if not h.strip():
            continue
        v_str, cell_truncated, fields, removed = truncate_chars(
            v_str, _ROW_CELL_MAX_CHARS, field=f"cell:{h}",
        )
        truncated = truncated or cell_truncated
        if cell_truncated:
            truncated_fields.extend(fields)
            truncated_chars += removed
        pairs.append(f"{h}: {v_str}")
    return pairs, truncated, absent_in, truncated_fields, truncated_chars


def row_to_embed_body(
    filename: str,
    sheet_name: str,
    headers: list[str],
    row: pd.Series,
    anchor_header: str | None = None,
    *,
    omit_empty: bool = False,
    df: pd.DataFrame | None = None,
) -> tuple[str, bool, list[str], list[str], int]:
    qa_lines, found_qa = build_qa_lines(headers, row, anchor_header, df)
    anchor_val = anchor_value_from_row(headers, row, anchor_header)
    has_answer = any(line.startswith("Answer:") for line in qa_lines)
    truncated_fields: list[str] = []
    truncated_chars = 0
    if found_qa and has_answer:
        lines = [f"[Source: {filename} | Sheet: {sheet_name}]"]
        if anchor_val:
            lines.append(f"[Anchor: {anchor_val}]")
        lines.extend(qa_lines)
        body = "\n".join(lines)
        body, truncated, fields, removed = truncate_chars(body, _ROW_TEXT_MAX_CHARS, field="embed_body")
        if truncated:
            truncated_fields.extend(fields)
            truncated_chars += removed
        return body, truncated, [], truncated_fields, truncated_chars
    pairs, truncated, absent_in, pair_fields, pair_removed = collect_row_kv_pairs(
        headers, row, anchor_header, omit_empty=omit_empty,
    )
    truncated_fields.extend(pair_fields)
    truncated_chars += pair_removed
    if not pairs and not anchor_val:
        return "", False, absent_in, truncated_fields, truncated_chars
    body = " | ".join(pairs)
    body, row_truncated, fields, removed = truncate_chars(body, _ROW_TEXT_MAX_CHARS, field="embed_body")
    truncated = truncated or row_truncated
    if row_truncated:
        truncated_fields.extend(fields)
        truncated_chars += removed
    if anchor_val:
        body = f"[Anchor: {anchor_val}] | {body}" if body else f"[Anchor: {anchor_val}]"
    return f"[Source: {filename} | Sheet: {sheet_name}]\n{body}", truncated, absent_in, truncated_fields, truncated_chars


def _infer_column_type(series: pd.Series) -> str:
    sample = series.replace("", pd.NA).dropna().astype(str).head(30)
    if sample.empty:
        return "text"
    lower = sample.str.lower()
    if lower.isin({"y", "n", "yes", "no", "true", "false"}).all():
        return "boolean"
    numeric = 0
    for value in sample:
        try:
            float(str(value).replace(",", "").replace("%", ""))
            numeric += 1
        except ValueError:
            pass
    if numeric >= max(1, len(sample) // 2):
        return "number"
    if sample.str.match(_PERIOD_HEADER_RE).any():
        return "date"
    return "text"


def infer_column_types(df: pd.DataFrame, headers: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for col in headers:
        if col not in df.columns:
            continue
        col_data = df[col]
        if isinstance(col_data, pd.DataFrame):
            col_data = col_data.iloc[:, 0]
        out[col] = _infer_column_type(col_data)
    return out


def make_sheet_summary(
    filename: str, sheet_name: str, headers: list[str], df: pd.DataFrame,
) -> tuple[str, dict[str, object]]:
    col_str = " | ".join(headers)
    row_count = len(df)
    lines = [
        f"[Source: {filename} | Sheet: {sheet_name}]",
        f"Sheet '{sheet_name}' contains {row_count} data rows.",
        f"Columns: {col_str}.",
    ]
    column_types = infer_column_types(df, headers)
    value_hints: list[str] = []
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
        elif len(unique_vals) > 12:
            sample = ", ".join(str(v) for v in list(unique_vals)[:3])
            value_hints.append(f"{col}: [high-cardinality text; e.g. {sample}]")
    if value_hints:
        lines.append("Value ranges — " + " | ".join(value_hints) + ".")
    for _, row in df.iterrows():
        pairs = [
            f"{h}: {str(v).strip()}"
            for h, v in zip(headers, row)
            if not cell_is_empty(v)
        ]
        if len(pairs) >= 2:
            lines.append("Example row: " + " | ".join(pairs[:8]))
            break
    summary_meta = {
        "columns": headers,
        "column_types_json": json.dumps(column_types, ensure_ascii=False),
    }
    return "\n".join(lines), summary_meta


def one_line_sheet_context(filename: str, sheet_name: str) -> str:
    return f"Context: {filename} | Sheet: {sheet_name}"
