"""Resolve effective tabular ingest settings per sheet and file."""

from __future__ import annotations

import dataclasses
import fnmatch
from typing import Any


@dataclasses.dataclass(frozen=True)
class SheetTabularConfig:
    anchor_column: str | None = None
    anchor_column_index: int | None = None
    excel_flatten_merges: bool | None = None
    matrix_threshold: float | None = None
    transposed_threshold: float | None = None
    pivot_threshold: float | None = None
    min_shape_confidence: float | None = None
    group_summary_max_rows: int | None = None
    shape_type: str | None = None


def _coerce_bool(value: object) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1", "yes"}:
        return True
    if text in {"false", "0", "no"}:
        return False
    return None


def _coerce_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _coerce_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _config_from_mapping(raw: dict[str, Any]) -> SheetTabularConfig:
    anchor = raw.get("anchor_column")
    anchor_name = str(anchor).strip() if anchor is not None else None
    if anchor_name == "":
        anchor_name = None
    shape_type = raw.get("shape_type")
    shape_name = str(shape_type).strip().lower() if shape_type is not None else None
    if shape_name == "":
        shape_name = None
    return SheetTabularConfig(
        anchor_column=anchor_name,
        anchor_column_index=_coerce_int(raw.get("anchor_column_index")),
        excel_flatten_merges=_coerce_bool(raw.get("excel_flatten_merges")),
        matrix_threshold=_coerce_float(raw.get("matrix_threshold")),
        transposed_threshold=_coerce_float(raw.get("transposed_threshold")),
        pivot_threshold=_coerce_float(raw.get("pivot_threshold")),
        min_shape_confidence=_coerce_float(raw.get("min_shape_confidence")),
        group_summary_max_rows=_coerce_int(raw.get("group_summary_max_rows")),
        shape_type=shape_name,
    )


def _merge_configs(base: SheetTabularConfig, override: SheetTabularConfig) -> SheetTabularConfig:
    return SheetTabularConfig(
        anchor_column=override.anchor_column if override.anchor_column is not None else base.anchor_column,
        anchor_column_index=(
            override.anchor_column_index
            if override.anchor_column_index is not None
            else base.anchor_column_index
        ),
        excel_flatten_merges=(
            override.excel_flatten_merges
            if override.excel_flatten_merges is not None
            else base.excel_flatten_merges
        ),
        matrix_threshold=(
            override.matrix_threshold if override.matrix_threshold is not None else base.matrix_threshold
        ),
        transposed_threshold=(
            override.transposed_threshold
            if override.transposed_threshold is not None
            else base.transposed_threshold
        ),
        pivot_threshold=(
            override.pivot_threshold if override.pivot_threshold is not None else base.pivot_threshold
        ),
        min_shape_confidence=(
            override.min_shape_confidence
            if override.min_shape_confidence is not None
            else base.min_shape_confidence
        ),
        group_summary_max_rows=(
            override.group_summary_max_rows
            if override.group_summary_max_rows is not None
            else base.group_summary_max_rows
        ),
        shape_type=override.shape_type if override.shape_type is not None else base.shape_type,
    )


def _coerce_threshold(value: object, default: float) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _global_tabular_config() -> SheetTabularConfig:
    from local_rag.runtime_config.access import active_rag_config

    ingest = active_rag_config().ingest
    return SheetTabularConfig(
        anchor_column=ingest.anchor_column,
        anchor_column_index=ingest.anchor_column_index,
        excel_flatten_merges=ingest.excel_flatten_merges,
        matrix_threshold=_coerce_threshold(getattr(ingest, "tabular_matrix_threshold", None), 0.5),
        transposed_threshold=_coerce_threshold(getattr(ingest, "tabular_transposed_threshold", None), 0.5),
        pivot_threshold=_coerce_threshold(getattr(ingest, "tabular_pivot_threshold", None), 0.5),
        min_shape_confidence=_coerce_threshold(getattr(ingest, "tabular_min_shape_confidence", None), 0.5),
        group_summary_max_rows=int(_coerce_threshold(getattr(ingest, "tabular_group_summary_max_rows", None), 20)),
    )


def _file_override(source_name: str, file_overrides: dict[str, dict[str, Any]]) -> SheetTabularConfig | None:
    for pattern, raw in file_overrides.items():
        if fnmatch.fnmatch(source_name, pattern) or fnmatch.fnmatch(source_name.lower(), pattern.lower()):
            return _config_from_mapping(raw if isinstance(raw, dict) else {})
    return None


def resolve_sheet_config(source_name: str, sheet_name: str) -> SheetTabularConfig:
    """Merge global ingest config with file- and sheet-level overrides."""
    from local_rag.runtime_config.access import active_rag_config

    ingest = active_rag_config().ingest
    effective = _global_tabular_config()
    file_cfg = _file_override(source_name, ingest.tabular_file_overrides)
    if file_cfg is not None:
        effective = _merge_configs(effective, file_cfg)
    sheet_raw = ingest.tabular_sheet_overrides.get(sheet_name)
    if isinstance(sheet_raw, dict):
        effective = _merge_configs(effective, _config_from_mapping(sheet_raw))
    return effective
