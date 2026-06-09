"""Map normalized ingest chunk payloads to ChromaDB metadata rows."""

from __future__ import annotations

import logging

from local_rag.ingest.corpus_tags import load_corpus_tags, merge_corpus_tags_into_meta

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
)
_log = logging.getLogger(__name__)


def scope_fields_for_active_project() -> dict[str, str]:
    """Org/collection scope metadata for the active ingest manifest."""
    try:
        from local_rag.runtime_config.state import get_request_manifest
        from local_rag.org.storage import resolve_project_org_context

        active = get_request_manifest()
        if active is None:
            return {}
        project_id = str(getattr(active, "project_id", "") or "")
        if not project_id:
            return {}
        fields: dict[str, str] = {"project_id": project_id}
        try:
            org_id, node_id = resolve_project_org_context(project_id)
        except Exception as exc:
            _log.warning("Failed to resolve org scope for project %s: %s", project_id, exc)
            return fields
        if org_id:
            fields["org_id"] = org_id
        if node_id:
            fields["structure_node_id"] = node_id
        return fields
    except Exception as exc:
        _log.warning("Failed to resolve ingest scope metadata: %s", exc)
        return {}


def chunk_item_to_index_meta(
    item: dict,
    *,
    source: str,
    file_type: str,
    doc_hash: str,
    ingested_at: str,
    chunk_index: int,
    scope_fields: dict[str, str] | None = None,
) -> dict:
    """
    Build index metadata for a chunk payload (backend-neutral).

    Tag precedence: global corpus_tags (env) first, then doc_tags (LLM) override on collision.
    """
    from local_rag.index.chunk_schema import coerce_metadata_row

    meta_row: dict = {
        "source": source,
        "type": file_type,
        "page": item["page"],
        "total": item["total"],
        "heading": item.get("heading", ""),
        "doc_hash": doc_hash,
        "ingested_at": ingested_at,
        "chunk_index": chunk_index,
    }
    for key in _OPTIONAL_META_KEYS:
        value = item.get(key)
        if value is None or value == "":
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
    global_tags = load_corpus_tags()
    if global_tags:
        merge_corpus_tags_into_meta(meta_row, global_tags)
    doc_tags = item.get("doc_tags")
    if isinstance(doc_tags, dict):
        merge_corpus_tags_into_meta(meta_row, doc_tags)
    extra = scope_fields if scope_fields is not None else scope_fields_for_active_project()
    for key, value in extra.items():
        if value:
            meta_row[key] = str(value)
    from local_rag.security.document_acl import acl_fields_for_ingest

    for key, value in acl_fields_for_ingest().items():
        if value:
            meta_row[key] = str(value)
    return dict(coerce_metadata_row(meta_row))


def chunk_item_to_chroma_meta(*args, **kwargs) -> dict:
    """Deprecated alias for :func:`chunk_item_to_index_meta`."""
    return chunk_item_to_index_meta(*args, **kwargs)
