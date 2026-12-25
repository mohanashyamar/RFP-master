"""Canonical chunk index metadata schema (backend-neutral)."""

from __future__ import annotations

import math
from typing import Any

REQUIRED_META_KEYS: frozenset[str] = frozenset({
    "source",
    "type",
    "page",
    "total",
    "heading",
    "doc_hash",
    "ingested_at",
    "chunk_index",
})

OPTIONAL_META_KEYS: frozenset[str] = frozenset({
    "rerank_text",
    "content_hash",
    "ingest_source",
    "section_id",
    "parent_text",
    "access_mode",
    "access_read",
    "pii_detected",
    "org_id",
    "project_id",
    "structure_node_id",
    "team",
    "doc_year",
    "corpus_type",
    "business_unit",
    "source_last_modified",
    "chunk_kind",
    "sheet_name",
    "row_index",
    "truncated",
    "group_label",
    "absent_in",
    "absent_in_truncated",
    "absent_in_count",
    "period",
    "column_index",
    "source_row",
    "source_encoding",
    "excel_table_name",
    "zone",
    "rows_total",
    "rows_included",
    "columns",
    "column_types_json",
    "truncated_fields",
    "truncated_chars",
    "bboxes",
    "section_heading",
    "block_type",
})

ALLOWED_META_KEYS: frozenset[str] = REQUIRED_META_KEYS | OPTIONAL_META_KEYS

_SCALAR_TYPES = (str, int, float, bool)


def normalize_document_type(value: str) -> str:
    """Return the canonical lowercase document type."""
    return value.strip().lower()


def split_absent_in_values(value: str) -> list[str]:
    """Split a legacy comma-joined absent_in string into member names."""
    return [part.strip() for part in value.split(",") if part.strip()]


def _is_valid_scalar(value: Any) -> bool:
    if not isinstance(value, _SCALAR_TYPES):
        return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    return True


def _coerce_scalar(key: str, value: str | int | float | bool) -> str | int | float | bool | list:
    if key == "type" and isinstance(value, str):
        return normalize_document_type(value)
    if key == "absent_in" and isinstance(value, str) and value.strip():
        return split_absent_in_values(value)
    return value


def coerce_metadata_row(raw: dict[str, Any]) -> dict[str, str | int | float | bool | list]:
    """Flatten values to types supported by Chroma, Qdrant payload, and JSONB.

    Lists of finite scalars are kept so Chroma $contains can match array members.
    Non-finite floats (NaN/Inf) are dropped to keep JSON/JSONB serialization valid.
    """
    out: dict[str, str | int | float | bool | list] = {}
    for key, value in raw.items():
        if value is None or value == "":
            continue
        if isinstance(value, float) and not math.isfinite(value):
            continue
        if isinstance(value, _SCALAR_TYPES):
            out[key] = _coerce_scalar(key, value)
            continue
        if key == "bboxes" and isinstance(value, list):
            from local_rag.ingest.pdf_layout import serialize_bboxes_metadata

            serialized = serialize_bboxes_metadata(value)
            if serialized:
                out[key] = serialized
            continue
        if isinstance(value, list) and value and all(_is_valid_scalar(item) for item in value):
            out[key] = list(value)
            continue
        out[key] = str(value)
    return out


def validate_index_metadata(raw: dict[str, Any], *, strict: bool = False) -> list[str]:
    """Return validation errors; empty list when valid."""
    errors: list[str] = []
    for key in REQUIRED_META_KEYS:
        if key not in raw or raw[key] in (None, ""):
            errors.append(f"missing required metadata key: {key}")
    if strict:
        for key in raw:
            if key not in ALLOWED_META_KEYS:
                errors.append(f"unknown metadata key: {key}")
    return errors
