"""Optional ingest metadata field mapping helpers."""

from __future__ import annotations

_OPTIONAL_META_KEYS = (
    "rerank_text",
    "content_hash",
    "ingest_source",
    "section_id",
    "parent_text",
    "access_mode",
    "access_read",
    "pii_detected",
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
)


def apply_optional_meta_keys(item: dict, meta_row: dict) -> None:
    for key in _OPTIONAL_META_KEYS:
        value = item.get(key)
        if value is None or value == "" or value == []:
            continue
        if key == "truncated":
            meta_row[key] = bool(value)
            continue
        if key == "row_index":
            try:
                meta_row[key] = int(value)
            except (TypeError, ValueError):
                meta_row[key] = value
            continue
        meta_row[key] = value


def merge_corpus_tags(meta_row: dict, item: dict) -> None:
    from local_rag.ingest.corpus_tags import (
        allowed_tag_keys_for_ingest,
        load_corpus_tags,
        merge_corpus_tags_into_meta,
    )

    allowed_keys = allowed_tag_keys_for_ingest()
    global_tags = load_corpus_tags()
    if global_tags:
        merge_corpus_tags_into_meta(meta_row, global_tags, allowed_keys=allowed_keys)
    doc_tags = item.get("doc_tags")
    if isinstance(doc_tags, dict):
        merge_corpus_tags_into_meta(meta_row, doc_tags, allowed_keys=allowed_keys)


def merge_scope_and_acl(meta_row: dict, scope_fields: dict[str, str]) -> None:
    from local_rag.security.document_acl import acl_fields_for_ingest

    for key, value in scope_fields.items():
        if value:
            meta_row[key] = str(value)
    for key, value in acl_fields_for_ingest().items():
        if value:
            meta_row[key] = str(value)
