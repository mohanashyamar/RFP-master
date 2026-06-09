"""Heuristic sheet shape detection before chunking."""

from __future__ import annotations

import pandas as pd

from local_rag.ingest.tabular.constants import (
    _FLAT_FALLBACK_CONFIDENCE,
    _MATRIX_VOCAB,
    _PERIOD_HEADER_RE,
    _VALUE_HEADER_HINTS,
)
from local_rag.ingest.tabular.normalize import (
    detect_multi_header_rows,
    detect_zone_divider_row,
)
from local_rag.ingest.tabular.types import ShapeReport, SheetShapeType


def _cell_text(value: object) -> str:
    return str(value).strip().lower()


def _is_period_header(header: str) -> bool:
    text = header.strip()
    if not text:
        return False
    return bool(_PERIOD_HEADER_RE.match(text))


def _is_value_header(header: str) -> bool:
    text = header.strip().lower()
    if not text:
        return False
    if _is_period_header(header):
        return True
    return text in _VALUE_HEADER_HINTS


def _matrix_score(df: pd.DataFrame) -> float:
    if df.empty or len(df.columns) < 3 or len(df) < 2:
        return 0.0
    interior = 0
    vocab_hits = 0
    for _, row in df.iterrows():
        for val in row:
            text = _cell_text(val)
            if not text:
                continue
            interior += 1
            if text in _MATRIX_VOCAB or text in {"0", "1"}:
                vocab_hits += 1
    if interior == 0:
        return 0.0
    ratio = vocab_hits / interior
    return ratio if ratio >= 0.5 else 0.0


def _transposed_score(headers: list[str]) -> float:
    if len(headers) < 3:
        return 0.0
    value_cols = [h for h in headers[1:] if _is_value_header(h)]
    if len(value_cols) >= 2:
        return min(1.0, len(value_cols) / max(1, len(headers) - 1))
    non_label = headers[1:]
    if len(non_label) >= 3:
        distinct = len({h.strip().lower() for h in non_label if h.strip()})
        if distinct >= len(non_label) * 0.6:
            return 0.55
    return 0.0


def _transposed_value_columns(headers: list[str]) -> tuple[str, ...]:
    period_cols = tuple(h for h in headers[1:] if _is_period_header(h))
    if period_cols:
        return period_cols
    hint_cols = tuple(h for h in headers[1:] if _is_value_header(h))
    if len(hint_cols) >= 2:
        return hint_cols
    if len(headers) >= 4:
        return tuple(headers[1:])
    return ()


def _pivot_group_score(df: pd.DataFrame) -> float:
    if df.empty or len(df.columns) < 2:
        return 0.0
    first_col = df.columns[0]
    values = [str(v).strip() for v in df[first_col] if str(v).strip()]
    if len(values) < 4:
        return 0.0
    unique = len(set(values))
    repetition = 1 - (unique / len(values))
    second_unique = len({str(v).strip() for v in df.iloc[:, 1] if str(v).strip()})
    if repetition >= 0.3 and second_unique >= unique * 0.5:
        return repetition
    return 0.0


def detect_category_column(headers: list[str], df: pd.DataFrame) -> str | None:
    """Detect a repeating label column on FLAT/MATRIX sheets."""
    if df.empty or not headers:
        return None
    first_col = headers[0]
    values = [str(v).strip() for v in df[first_col] if str(v).strip()]
    if len(values) < 4:
        return None
    unique = len(set(values))
    repetition = 1 - (unique / len(values))
    if repetition >= 0.3:
        return first_col
    return None


def detect_sheet_shape(
    raw_df: pd.DataFrame,
    *,
    matrix_threshold: float = 0.5,
    transposed_threshold: float = 0.5,
    pivot_threshold: float = 0.5,
) -> ShapeReport:
    """Classify sheet structure before normalization."""
    if raw_df.empty:
        return ShapeReport(
            shape_type=SheetShapeType.FLAT,
            header_rows=(0,),
            data_start_row=1,
            confidence=0.5,
        )
    divider = detect_zone_divider_row(raw_df)
    if divider is not None:
        return ShapeReport(
            shape_type=SheetShapeType.TWO_ZONE,
            header_rows=(0,),
            data_start_row=0,
            zone_divider_row=divider,
            confidence=0.8,
        )
    matrix_conf = _matrix_score(raw_df)
    if matrix_conf >= matrix_threshold:
        return ShapeReport(
            shape_type=SheetShapeType.MATRIX,
            header_rows=(0,),
            data_start_row=1,
            confidence=matrix_conf,
        )
    multi = detect_multi_header_rows(raw_df)
    if multi is not None:
        return ShapeReport(
            shape_type=SheetShapeType.MULTI_HEADER,
            header_rows=multi,
            data_start_row=multi[-1] + 1,
            confidence=0.85,
        )
    headers = [str(c) for c in raw_df.columns]
    trans_conf = _transposed_score(headers)
    if trans_conf >= transposed_threshold:
        value_cols = _transposed_value_columns(headers)
        return ShapeReport(
            shape_type=SheetShapeType.TRANSPOSED,
            header_rows=(0,),
            data_start_row=1,
            value_columns=value_cols,
            confidence=trans_conf,
        )
    pivot_conf = _pivot_group_score(raw_df)
    if pivot_conf >= pivot_threshold:
        group_col = str(raw_df.columns[0])
        return ShapeReport(
            shape_type=SheetShapeType.PIVOT_GROUP,
            header_rows=(0,),
            data_start_row=1,
            group_columns=(group_col,),
            confidence=pivot_conf,
        )
    return ShapeReport(
        shape_type=SheetShapeType.FLAT,
        header_rows=(0,),
        data_start_row=1,
        confidence=_FLAT_FALLBACK_CONFIDENCE,
    )


def group_label_for_row(
    headers: list[str], row: pd.Series, group_columns: tuple[str, ...],
) -> str:
    parts: list[str] = []
    for col in group_columns:
        if col in headers:
            val = str(row[col]).strip()
            if val:
                parts.append(val)
    return " / ".join(parts)
