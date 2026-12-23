"""Map normalized ingest chunk payloads to ChromaDB metadata rows."""

from __future__ import annotations

from local_rag.ingest.chunk_meta_optional import (
    apply_optional_meta_keys,
    merge_corpus_tags,
    merge_scope_and_acl,
)
from local_rag.org.isolation import OrgIsolationError


def _scope_fields_from_project(
    project_id: str,
    *,
    used_fallback: bool = False,
) -> dict[str, str]:
    from local_rag.logger import log
    from local_rag.org.storage import resolve_project_org_context

    org_id, node_id = resolve_project_org_context(project_id)
    if not org_id:
        raise OrgIsolationError(
            f"Collection {project_id!r} is not linked to an organization. "
            "Link it in the workspace before ingest.",
        )
    if used_fallback:
        log.warning(
            "scope_fields_for_active_project: request manifest missing; "
            "resolved scope from active org/project context (project_id=%s, org_id=%s)",
            project_id,
            org_id,
        )
    fields: dict[str, str] = {"project_id": project_id, "org_id": org_id}
    if node_id:
        fields["structure_node_id"] = node_id
    return fields


def scope_fields_for_active_project() -> dict[str, str]:
    """Org/collection scope metadata for the active ingest manifest."""
    from local_rag.org.context import get_active_org_id
    from local_rag.project.context import get_active_project_id
    from local_rag.runtime_config.state import get_request_manifest

    active = get_request_manifest()
    if active is not None:
        project_id = str(getattr(active, "project_id", "") or "")
        if project_id:
            return _scope_fields_from_project(project_id)
    project_id = (get_active_project_id() or "").strip()
    org_id = (get_active_org_id() or "").strip()
    if project_id and org_id:
        return _scope_fields_from_project(project_id, used_fallback=True)
    raise OrgIsolationError(
        "Ingest scope metadata requires an active project manifest or org/project context. "
        "Run ingest under project_runtime_scope or set active org and project before indexing.",
    )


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
        "type": str(file_type).lower(),
        "page": item["page"],
        "total": item["total"],
        "heading": item.get("heading", ""),
        "doc_hash": doc_hash,
        "ingested_at": ingested_at,
        "chunk_index": chunk_index,
    }
    apply_optional_meta_keys(item, meta_row)
    merge_corpus_tags(meta_row, item)
    extra = scope_fields if scope_fields is not None else scope_fields_for_active_project()
    merge_scope_and_acl(meta_row, extra)
    return dict(coerce_metadata_row(meta_row))


def chunk_item_to_chroma_meta(*args, **kwargs) -> dict:
    """Deprecated alias for :func:`chunk_item_to_index_meta`."""
    return chunk_item_to_index_meta(*args, **kwargs)
