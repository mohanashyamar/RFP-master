"""Tabular dataframe normalization: headers, zones, group labels."""

from __future__ import annotations

import pandas as pd

from local_rag.ingest.tabular.columns import (
    clean_headers,
    collapse_duplicate_header_columns,
    dedupe_column_names,
    friendly_column_names,
)
from local_rag.ingest.tabular.constants import (
    _EMPTY_CELL_VALUES,
    _SECTION_LABEL_MAX_CHARS,
    _SEPARATOR_ROW_MARKERS,
    _UNIFORM_ROW_VALUE_ALLOWLIST,
)
from local_rag.ingest.tabular.types import NormalizeStats


def looks_numeric_cell(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    try:
        float(text.replace(",", ""))
        return True
    except ValueError:
        return False


def score_header_candidate_row(row: pd.Series) -> int:
    labels: list[str] = []
    string_like = 0
    for value in row:
        text = str(value).strip()
        if text in _EMPTY_CELL_VALUES:
            continue
        labels.append(text)
        if not looks_numeric_cell(text):
            string_like += 1
    distinct = len(set(labels))
    if distinct < 2:
        return 0
    return distinct * 10 + string_like + len(labels)


def find_true_header_row_index(df: pd.DataFrame, max_scan: int = 10) -> int | None:
    if df.empty:
        return None
    best_idx: int | None = None
    best_score = 0
    for i in range(min(max_scan, len(df))):
        score = score_header_candidate_row(df.iloc[i])
        if score > best_score:
            best_score = score
            best_idx = i
    if best_idx is None or best_score < 20:
        return None
    return best_idx


def _row_label_count(row: pd.Series) -> int:
    return len({
        str(v).strip() for v in row
        if str(v).strip() not in _EMPTY_CELL_VALUES
    })


def _row_fill_ratio(row: pd.Series) -> float:
    total = len(row)
    if total == 0:
        return 0.0
    filled = sum(1 for v in row if str(v).strip() not in _EMPTY_CELL_VALUES)
    return filled / total


def row_looks_like_preamble(row: pd.Series) -> bool:
    """True when a row is sparse prose rather than tabular header/data."""
    if _row_label_count(row) == 0:
        return False
    if _row_fill_ratio(row) > 0.6 and _row_label_count(row) >= 3:
        return False
    return True


def _is_merged_group_header_pair(row0: pd.Series, _row1: pd.Series, d0: int, d1: int) -> bool:
    if d0 < 2 or d1 < 3 or d1 < d0:
        return False
    labels0 = [str(v).strip() for v in row0 if str(v).strip() not in _EMPTY_CELL_VALUES]
    if len(labels0) < 2:
        return False
    distinct0 = len(set(labels0))
    repeat_ratio = 1.0 - (distinct0 / len(labels0))
    return repeat_ratio >= 0.25


def detect_multi_header_rows(df: pd.DataFrame) -> tuple[int, ...] | None:
    """Return (row0, row1) indices when stacked headers are likely."""
    if len(df) < 3:
        return None
    row0 = df.iloc[0]
    row1 = df.iloc[1]
    d0 = _row_label_count(row0)
    d1 = _row_label_count(row1)
    if d0 < 2 or d1 < 2:
        return None
    compound: list[str] = []
    for a, b in zip(row0, row1):
        top = str(a).strip()
        sub = str(b).strip()
        if top in _EMPTY_CELL_VALUES and sub in _EMPTY_CELL_VALUES:
            continue
        label = f"{top}_{sub}".strip("_") if top and sub else (top or sub)
        compound.append(label)
    distinct_compound = len(set(compound))
    if distinct_compound >= max(d0, d1) + 1:
        return (0, 1)
    if _is_merged_group_header_pair(row0, row1, d0, d1):
        return (0, 1)
    return None


def apply_compound_header_rows(df: pd.DataFrame, header_rows: tuple[int, ...]) -> pd.DataFrame:
    if len(header_rows) == 1:
        return _apply_single_header_row(df, header_rows[0])
    if len(header_rows) != 2:
        return df
    top = df.iloc[header_rows[0]]
    sub = df.iloc[header_rows[1]]
    new_headers: list[str] = []
    carry_top = ""
    for i, (a, b) in enumerate(zip(top, sub)):
        top_val = str(a).strip()
        sub_val = str(b).strip()
        if top_val not in _EMPTY_CELL_VALUES:
            carry_top = top_val
        elif carry_top:
            top_val = carry_top
        if top_val in _EMPTY_CELL_VALUES and sub_val in _EMPTY_CELL_VALUES:
            new_headers.append(f"Column_{i + 1}")
        elif top_val and sub_val and top_val != sub_val:
            new_headers.append(f"{top_val}_{sub_val}")
        else:
            new_headers.append(top_val or sub_val or f"Column_{i + 1}")
    body = df.iloc[header_rows[1] + 1 :].copy()
    headers = dedupe_column_names(friendly_column_names(clean_headers(new_headers)))
    keep = collapse_duplicate_header_columns(headers)
    body = body.iloc[:, keep]
    body.columns = [headers[i] for i in keep]
    return body.reset_index(drop=True)


def _apply_single_header_row(df: pd.DataFrame, header_idx: int) -> pd.DataFrame:
    header_cells = df.iloc[header_idx]
    new_headers: list[str] = []
    for i, value in enumerate(header_cells):
        label = str(value).strip()
        if label in _EMPTY_CELL_VALUES:
            new_headers.append(f"Column_{i + 1}")
        else:
            new_headers.append(label)
    body = df.iloc[header_idx + 1 :].copy()
    headers = dedupe_column_names(friendly_column_names(clean_headers(new_headers)))
    keep = collapse_duplicate_header_columns(headers)
    body = body.iloc[:, keep]
    body.columns = [headers[i] for i in keep]
    return body.reset_index(drop=True)


def promote_header_row_if_generic(df: pd.DataFrame) -> pd.DataFrame:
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
    headers = dedupe_column_names(friendly_column_names(clean_headers(new_headers)))
    keep = collapse_duplicate_header_columns(headers)
    df = df.iloc[1:, keep]
    df.columns = [headers[i] for i in keep]
    return df.reset_index(drop=True)


def extract_flat_preamble(df: pd.DataFrame) -> tuple[list[str], pd.DataFrame, int]:
    """Split prose-like rows above the detected header on non-two-zone sheets."""
    multi = detect_multi_header_rows(df)
    if multi is not None:
        return [], df, 0
    header_idx = find_true_header_row_index(df)
    if header_idx is None or header_idx == 0:
        return [], df, 0
    lines: list[str] = []
    for i in range(header_idx):
        row = df.iloc[i]
        if not row_looks_like_preamble(row):
            continue
        cells = [str(v).strip() for v in row if str(v).strip() not in _EMPTY_CELL_VALUES]
        if cells:
            lines.append(" | ".join(cells))
    if not lines:
        return [], df, 0
    return lines, df.iloc[header_idx:].reset_index(drop=True), header_idx


def apply_true_header_row(df: pd.DataFrame, stats: NormalizeStats | None = None) -> pd.DataFrame:
    multi = detect_multi_header_rows(df)
    if multi is not None:
        if stats is not None:
            stats.rows_dropped_above_header = multi[-1] + 1
        return apply_compound_header_rows(df, multi)
    header_idx = find_true_header_row_index(df)
    cols = [str(c) for c in df.columns]
    generic_cols = bool(cols) and all(c.startswith("Column_") for c in cols)
    if header_idx is None:
        return promote_header_row_if_generic(df)
    if header_idx == 0 and not generic_cols:
        return _apply_column_collapse_only(df)
    if stats is not None:
        stats.rows_dropped_above_header = header_idx
    header_cells = df.iloc[header_idx]
    new_headers: list[str] = []
    for i, value in enumerate(header_cells):
        label = str(value).strip()
        if label in _EMPTY_CELL_VALUES:
            new_headers.append(f"Column_{i + 1}")
        else:
            new_headers.append(label)
    if sum(1 for h in new_headers if not h.startswith("Column_")) < 2:
        return promote_header_row_if_generic(df)
    return _apply_single_header_row(df, header_idx)


def _apply_column_collapse_only(df: pd.DataFrame) -> pd.DataFrame:
    headers = dedupe_column_names(friendly_column_names(clean_headers(df.columns)))
    keep = collapse_duplicate_header_columns(headers)
    if len(keep) == len(df.columns):
        return df
    out = df.iloc[:, keep].copy()
    out.columns = [headers[i] for i in keep]
    return out


def detect_zone_divider_row(df: pd.DataFrame, max_scan: int = 15) -> int | None:
    """Find row index separating prose preamble from dense table."""
    if len(df) < 4:
        return None
    for i in range(min(max_scan, len(df) - 2)):
        row = df.iloc[i]
        non_empty = [str(v).strip() for v in row if str(v).strip() not in _EMPTY_CELL_VALUES]
        if not non_empty:
            nxt = df.iloc[i + 1]
            if _row_label_count(nxt) >= 3:
                return i
        if len(non_empty) == 1 and _row_label_count(df.iloc[i + 1]) >= 3:
            return i
    return None


def split_two_zone_sheet(
    df: pd.DataFrame,
) -> tuple[list[str], pd.DataFrame, int]:
    """Return preamble text lines, table dataframe, divider row index."""
    divider = detect_zone_divider_row(df)
    if divider is None:
        return [], df, -1
    preamble_df = df.iloc[:divider]
    table_df = df.iloc[divider + 1 :].reset_index(drop=True)
    lines: list[str] = []
    for _, row in preamble_df.iterrows():
        cells = [str(v).strip() for v in row if str(v).strip() not in _EMPTY_CELL_VALUES]
        if cells:
            lines.append(" | ".join(cells))
    return lines, table_df, divider


def propagate_group_label_column(df: pd.DataFrame, col_name: str) -> pd.DataFrame:
    if col_name not in df.columns:
        return df
    df = df.copy()
    series = df[col_name].replace("", pd.NA)
    df[col_name] = series.ffill().fillna("")
    return df


def row_has_single_distinct_value(row: pd.Series) -> bool:
    distinct = {str(v).strip() for v in row if str(v).strip()}
    return len(distinct) <= 1


def is_section_label_row(row: pd.Series) -> bool:
    cells = [str(v).strip() for v in row if str(v).strip() not in _EMPTY_CELL_VALUES]
    if len(cells) != 1:
        return False
    label = cells[0]
    if len(label) > _SECTION_LABEL_MAX_CHARS or looks_numeric_cell(label):
        return False
    if label.endswith(":"):
        return True
    alpha = sum(1 for ch in label if ch.isalpha())
    return label.isupper() and alpha >= 3


def should_keep_uniform_row(row: pd.Series) -> bool:
    distinct = {str(v).strip().lower() for v in row if str(v).strip()}
    if len(distinct) != 1:
        return False
    value = next(iter(distinct))
    non_empty = sum(1 for v in row if str(v).strip())
    return non_empty >= 3 and value in _UNIFORM_ROW_VALUE_ALLOWLIST


def is_separator_row(row: pd.Series) -> bool:
    cells = [str(v).strip() for v in row if str(v).strip()]
    if not cells:
        return False
    return all(c in _SEPARATOR_ROW_MARKERS for c in cells)


def is_matrix_data_row(row: pd.Series) -> bool:
    """True when row looks like matrix compliance data (not a separator)."""
    from local_rag.ingest.tabular.constants import _MATRIX_VOCAB

    cells = [str(v).strip().lower() for v in row if str(v).strip()]
    if not cells:
        return False
    if all(c in _MATRIX_VOCAB or c in {"0", "1"} for c in cells):
        return True
    return not row_has_single_distinct_value(row)


def _should_drop_normalized_row(row: pd.Series, *, matrix_mode: bool) -> bool:
    if is_section_label_row(row):
        return False
    if should_keep_uniform_row(row):
        return False
    if row_has_single_distinct_value(row):
        if matrix_mode:
            return not is_matrix_data_row(row) and not is_separator_row(row)
        return True
    return False


def normalize_tabular_dataframe(
    df: pd.DataFrame,
    *,
    skip_single_value_drop: bool = False,
    matrix_mode: bool = False,
    stats: NormalizeStats | None = None,
) -> pd.DataFrame:
    df = df.copy()
    df = apply_true_header_row(df, stats=stats)
    headers = dedupe_column_names(friendly_column_names(clean_headers(df.columns)))
    keep = collapse_duplicate_header_columns(headers)
    if len(keep) < len(headers):
        df = df.iloc[:, keep]
    df.columns = [headers[i] for i in keep]
    df = df.replace("", pd.NA)
    df = df.dropna(how="all")
    df = df.dropna(axis=1, how="all")
    df = df.fillna("")
    if skip_single_value_drop and not matrix_mode:
        return df
    before = len(df)
    if matrix_mode or not skip_single_value_drop:
        df = df[~df.apply(lambda row: _should_drop_normalized_row(row, matrix_mode=matrix_mode), axis=1)]
    if stats is not None:
        stats.rows_dropped_single_value = before - len(df)
    return df
