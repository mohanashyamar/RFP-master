"""Types for tabular sheet shape detection and chunk emission."""

from __future__ import annotations

import dataclasses
from enum import Enum


class SheetShapeType(str, Enum):
    FLAT = "flat"
    MULTI_HEADER = "multi_header"
    TRANSPOSED = "transposed"
    TWO_ZONE = "two_zone"
    MATRIX = "matrix"
    PIVOT_GROUP = "pivot_group"


@dataclasses.dataclass(frozen=True)
class ShapeReport:
    shape_type: SheetShapeType
    header_rows: tuple[int, ...]
    data_start_row: int
    group_columns: tuple[str, ...] = ()
    value_columns: tuple[str, ...] = ()
    zone_divider_row: int | None = None
    confidence: float = 1.0
    table_shape: ShapeReport | None = None
    excel_table_name: str | None = None


@dataclasses.dataclass
class NormalizeStats:
    rows_dropped_above_header: int = 0
    rows_dropped_single_value: int = 0
    rows_dropped_min_chars: int = 0
    preamble_rows: int = 0
    preamble_rows_emitted: int = 0
    section_labels_emitted: int = 0
    source_row_base: int = 1
