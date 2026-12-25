"""Tabular chunk metadata field extraction."""

from __future__ import annotations

_TABULAR_CHUNK_KINDS = frozenset({
    "summary", "row", "column_slice", "group_summary", "zone_prose", "section_label",
})


def _set_stripped_str(fields: dict, section_meta: dict, key: str) -> None:
    raw = section_meta.get(key)
    if isinstance(raw, list):
        items = [str(item).strip() for item in raw if str(item).strip()]
        if items:
            fields[key] = items
        return
    value = (raw or "").strip() if isinstance(raw, str) or raw is None else str(raw).strip()
    if value:
        fields[key] = value


def _set_optional(fields: dict, section_meta: dict, key: str) -> None:
    value = section_meta.get(key)
    if value is not None:
        fields[key] = value


def _set_bool_flag(fields: dict, section_meta: dict, key: str) -> None:
    if section_meta.get(key):
        fields[key] = True


def tabular_meta_fields(section_meta: dict) -> dict:
    fields: dict = {}
    chunk_kind = section_meta.get("chunk_kind")
    if chunk_kind in _TABULAR_CHUNK_KINDS:
        fields["chunk_kind"] = chunk_kind
    for key in (
        "sheet_name",
        "group_label",
        "absent_in",
        "period",
        "source_encoding",
        "excel_table_name",
        "zone",
        "section_id",
        "parent_text",
        "columns",
        "column_types_json",
        "truncated_fields",
    ):
        _set_stripped_str(fields, section_meta, key)
    for key in ("row_index", "column_index", "source_row", "absent_in_count", "rows_total", "rows_included"):
        _set_optional(fields, section_meta, key)
    for key in ("truncated", "absent_in_truncated"):
        _set_bool_flag(fields, section_meta, key)
    truncated_chars = section_meta.get("truncated_chars")
    if truncated_chars is not None:
        fields["truncated_chars"] = int(truncated_chars)
    for key in ("section_heading", "block_type"):
        _set_stripped_str(fields, section_meta, key)
    raw_bboxes = section_meta.get("bboxes")
    if isinstance(raw_bboxes, list) and raw_bboxes:
        fields["bboxes"] = list(raw_bboxes)
    return fields
