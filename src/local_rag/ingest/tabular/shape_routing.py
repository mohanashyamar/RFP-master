"""Shape confidence gating and TWO_ZONE sub-shape resolution."""

from __future__ import annotations

import dataclasses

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


def resolve_emit_shape(
    raw_df: pd.DataFrame,
    *,
    sheet_cfg: SheetTabularConfig,
) -> ShapeReport:
    """Detect sheet shape, apply confidence floor, attach table sub-shape for TWO_ZONE."""
    if sheet_cfg.shape_type:
        try:
            forced = SheetShapeType(sheet_cfg.shape_type.strip().lower())
        except ValueError:
            forced = None
        if forced is not None:
            log.info("    Using manifest shape override: %s", forced.value)
            return ShapeReport(
                shape_type=forced,
                header_rows=(0,),
                data_start_row=1,
                confidence=1.0,
            )
    shape = detect_sheet_shape(
        raw_df,
        matrix_threshold=sheet_cfg.matrix_threshold or 0.5,
        transposed_threshold=sheet_cfg.transposed_threshold or 0.5,
        pivot_threshold=sheet_cfg.pivot_threshold or 0.5,
    )
    shape = apply_shape_confidence_floor(
        shape,
        min_confidence=sheet_cfg.min_shape_confidence or 0.5,
    )
    if shape.shape_type != SheetShapeType.TWO_ZONE:
        return shape
    from local_rag.ingest.tabular.normalize import detect_zone_divider_row

    divider = shape.zone_divider_row
    if divider is None:
        divider = detect_zone_divider_row(raw_df)
    if divider is None:
        return shape
    table_df = raw_df.iloc[divider + 1 :].reset_index(drop=True)
    if table_df.empty:
        return shape
    sub = detect_sheet_shape(
        table_df,
        matrix_threshold=sheet_cfg.matrix_threshold or 0.5,
        transposed_threshold=sheet_cfg.transposed_threshold or 0.5,
        pivot_threshold=sheet_cfg.pivot_threshold or 0.5,
    )
    sub = apply_shape_confidence_floor(
        sub,
        min_confidence=sheet_cfg.min_shape_confidence or 0.5,
    )
    return dataclasses.replace(shape, table_shape=sub)


def effective_chunk_shape(shape: ShapeReport) -> ShapeReport:
    """Return the shape that drives row/column/group emitters."""
    if shape.shape_type == SheetShapeType.TWO_ZONE and shape.table_shape is not None:
        return shape.table_shape
    return shape
