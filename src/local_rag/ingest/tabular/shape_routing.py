"""Shape confidence gating and TWO_ZONE sub-shape resolution."""

from __future__ import annotations

import dataclasses
from typing import cast

import pandas as pd

from local_rag.ingest.tabular.shape_detect import detect_sheet_shape
from local_rag.ingest.tabular.tabular_config import SheetTabularConfig
from local_rag.ingest.tabular.types import ShapeReport, SheetShapeType
from local_rag.logger import log


def apply_shape_confidence_floor(
    shape: ShapeReport,
    *,
    min_confidence: float,
) -> ShapeReport:
    """Downgrade weak detections to FLAT when below the confidence floor."""
    if shape.shape_type == SheetShapeType.FLAT or shape.confidence >= min_confidence:
        return shape
    log.info(
        "    Shape %s confidence %.2f below floor %.2f — treating as FLAT",
        shape.shape_type.value,
        shape.confidence,
        min_confidence,
    )
    return ShapeReport(
        shape_type=SheetShapeType.FLAT,
        header_rows=(0,),
        data_start_row=1,
        confidence=shape.confidence,
    )


def _manifest_shape_override(sheet_cfg: SheetTabularConfig) -> ShapeReport | None:
    if not sheet_cfg.shape_type:
        return None
    try:
        forced = SheetShapeType(sheet_cfg.shape_type.strip().lower())
    except ValueError:
        return None
    log.info("    Using manifest shape override: %s", forced.value)
    return ShapeReport(
        shape_type=forced,
        header_rows=(0,),
        data_start_row=1,
        confidence=1.0,
    )


def _detect_shape_for_frame(df: pd.DataFrame, sheet_cfg: SheetTabularConfig) -> ShapeReport:
    shape = detect_sheet_shape(
        df,
        matrix_threshold=sheet_cfg.matrix_threshold or 0.5,
        transposed_threshold=sheet_cfg.transposed_threshold or 0.5,
        pivot_threshold=sheet_cfg.pivot_threshold or 0.5,
    )
    return apply_shape_confidence_floor(
        shape,
        min_confidence=sheet_cfg.min_shape_confidence or 0.5,
    )


def _attach_two_zone_table_shape(
    raw_df: pd.DataFrame,
    shape: ShapeReport,
    sheet_cfg: SheetTabularConfig,
) -> ShapeReport:
    from local_rag.ingest.tabular.normalize import detect_zone_divider_row

    divider = shape.zone_divider_row or detect_zone_divider_row(raw_df)
    if divider is None:
        return shape
    table_df = raw_df.iloc[divider + 1 :].reset_index(drop=True)
    if table_df.empty:
        return shape
    sub = _detect_shape_for_frame(table_df, sheet_cfg)
    return cast(ShapeReport, dataclasses.replace(shape, table_shape=sub))


def resolve_emit_shape(
    raw_df: pd.DataFrame,
    *,
    sheet_cfg: SheetTabularConfig,
) -> ShapeReport:
    """Detect sheet shape, apply confidence floor, attach table sub-shape for TWO_ZONE."""
    forced = _manifest_shape_override(sheet_cfg)
    if forced is not None:
        return forced
    shape = _detect_shape_for_frame(raw_df, sheet_cfg)
    if shape.shape_type != SheetShapeType.TWO_ZONE:
        return shape
    return _attach_two_zone_table_shape(raw_df, shape, sheet_cfg)


def effective_chunk_shape(shape: ShapeReport) -> ShapeReport:
    """Return the shape that drives row/column/group emitters."""
    if shape.shape_type == SheetShapeType.TWO_ZONE and shape.table_shape is not None:
        return shape.table_shape
    return shape
