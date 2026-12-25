"""Organization document explorer helpers (filter-first, paginated)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

import chromadb
from chromadb.errors import NotFoundError

from local_rag.index.chroma_filters import build_chroma_where
from local_rag.index.dense.project_store import open_dense_store_for_project, resolve_project_index
from local_rag.org.storage import (
    ensure_project_bm25_dir,
    org_database,
    org_tenant,
    project_collection_name,
    resolve_project_org_context,
    resolve_vector_index_for_project,
)
from local_rag.logger import log
from local_rag.project.loader import load_manifest
from local_rag.workspace import collection_project_ids_for_scope, load_workspace
from local_rag.workspace.org import node_org_id

_MAX_PAGE_SIZE = 100
_DEFAULT_BATCH_SIZE = 5000
_ALLOWED_SORT_FIELDS = {"source", "project_id", "doc_type", "doc_year", "chunk_count"}
_DEFAULT_SORT = "source"
_FACET_FIELDS = (
    "project_id",
    "doc_type",
    "team",
    "doc_year",
    "corpus_type",
    "business_unit",
)

@dataclass(frozen=True)
class ExplorerFilters:
    filter_source: str = ""
    filter_source_query: str = ""
    filter_doc_type: str = ""
    filter_team: str = ""
    filter_doc_year: str = ""
    filter_corpus_type: str = ""
    filter_business_unit: str = ""
    filter_project_id: str = ""


@dataclass(frozen=True)
class ExplorerListRequest:
    scope_node_id: str
    page: int
    page_size: int
    sort_by: str
    sort_order: str
    filters: ExplorerFilters


def _clean(value: str | None) -> str:
    return str(value or "").strip()


def _open_project_collection(org_id: str, project_id: str):
    from local_rag.vectorstore.chroma_client import create_chroma_client

    manifest = load_manifest(project_id)
    index = resolve_vector_index_for_project(
        project_id,
        manifest.index if manifest else None,
    )
    coll_name = str(index.get("collection", project_collection_name(project_id)))
    tenant = str(index.get("tenant", "")).strip() or org_tenant(org_id)
    database = str(index.get("database", "")).strip() or org_database(org_id)
    client = create_chroma_client(
        tenant=tenant,
        database=database,
    )
    return client.get_collection(name=coll_name)


def _project_name_map(project_ids: list[str]) -> dict[str, str]:
    ws = load_workspace()
    out: dict[str, str] = {}
    for node in ws.nodes:
        if node.project_id and node.project_id in project_ids:
            out[node.project_id] = node.display_name or node.project_id
    return out


def _normalized_page(page: int, page_size: int) -> tuple[int, int]:
    return max(1, page), min(max(1, page_size), _MAX_PAGE_SIZE)


def _empty_list_payload(scope_node_id: str, page: int, page_size: int) -> dict[str, Any]:
    page_num, page_len = _normalized_page(page, page_size)
    return {
        "scope_node_id": scope_node_id,
        "page": page_num,
        "page_size": page_len,
        "total": 0,
        "items": [],
    }


def _empty_facets_payload(scope_node_id: str) -> dict[str, Any]:
    return {"scope_node_id": scope_node_id, "facets": {field: [] for field in _FACET_FIELDS}}


def _sorted_rows(rows: list[dict[str, Any]], *, sort_by: str, sort_order: str) -> list[dict[str, Any]]:
    field = sort_by if sort_by in _ALLOWED_SORT_FIELDS else _DEFAULT_SORT
    reverse = sort_order == "desc"
    if field == "chunk_count":
        return sorted(
            rows,
            key=lambda row: (int(row.get("chunk_count") or 0), str(row.get("source") or "").lower()),
            reverse=reverse,
        )
    return sorted(
        rows,
        key=lambda row: str(row.get(field) or "").lower(),
        reverse=reverse,
    )


def _facet_counts(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    facets: dict[str, list[dict[str, Any]]] = {}
    for field in _FACET_FIELDS:
        counts = Counter(str(row.get(field) or "").strip() for row in rows if str(row.get(field) or "").strip())
        facets[field] = [
            {"value": value, "count": count}
            for value, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        ]
    return facets


def _org_id_from_projects(project_ids: list[str]) -> str:
    for project_id in project_ids:
        oid, _ = resolve_project_org_context(project_id)
        if oid:
            return oid
    return ""


def _org_id_from_scope(scope_node_id: str, project_ids: list[str]) -> str:
    ws = load_workspace()
    node = ws.node_by_id(scope_node_id)
    if node is not None:
        resolved = node_org_id(node, ws) or ""
        if resolved:
            return resolved
    return _org_id_from_projects(project_ids)


def _scan_grouped_rows(
    *,
    collection,
    where: dict[str, Any] | None,
    project_names: dict[str, str],
    source_query: str,
    fallback_project_id: str,
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    skipped_missing_scope_meta = 0
    offset = 0
    source_q = _clean(source_query).lower()
    while True:
        batch = collection.get(
            include=["metadatas"],
            where=where,
            limit=_DEFAULT_BATCH_SIZE,
            offset=offset,
        )
        ids = list(batch.get("ids") or [])
        metas = list(batch.get("metadatas") or [])
        if not ids:
            break
        skipped_missing_scope_meta += _process_meta_batch(
            metas=metas,
            grouped=grouped,
            project_names=project_names,
            source_query=source_q,
            fallback_project_id=fallback_project_id,
        )
        if len(ids) < _DEFAULT_BATCH_SIZE:
            break
        offset += len(ids)
    if skipped_missing_scope_meta:
        log.warning(
            "Explorer skipped %s chunk metadata rows missing project_id/source.",
            skipped_missing_scope_meta,
        )
    return list(grouped.values())


def _apply_grouped_row(
    *,
    grouped: dict[tuple[str, str], dict[str, Any]],
    meta: dict[str, Any] | None,
    project_names: dict[str, str],
    source_query: str,
    fallback_project_id: str,
) -> bool:
    row = dict(meta or {})
    project_id = _clean(row.get("project_id")) or _clean(fallback_project_id)
    source = _clean(row.get("source"))
    if not project_id or not source:
        return False
    if source_query and source_query not in source.lower():
        return False
    key = (project_id, source)
    current = grouped.get(key)
    if current is None:
        current = {
            "project_id": project_id,
            "project_display_name": project_names.get(project_id, project_id),
            "source": source,
            "doc_type": _clean(row.get("type")),
            "team": _clean(row.get("team")),
            "doc_year": _clean(row.get("doc_year")),
            "corpus_type": _clean(row.get("corpus_type")),
            "business_unit": _clean(row.get("business_unit")),
            "chunk_count": 0,
        }
        grouped[key] = current
    current["chunk_count"] = int(current["chunk_count"]) + 1
    return True


def _meta_missing_scope_fields(meta: dict[str, Any] | None) -> bool:
    row = dict(meta or {})
    return not _clean(row.get("project_id")) or not _clean(row.get("source"))


def _process_meta_batch(
    *,
    metas: list[dict[str, Any] | None],
    grouped: dict[tuple[str, str], dict[str, Any]],
    project_names: dict[str, str],
    source_query: str,
    fallback_project_id: str,
) -> int:
    skipped_missing_scope_meta = 0
    for meta in metas:
        added = _apply_grouped_row(
            grouped=grouped,
            meta=meta,
            project_names=project_names,
            source_query=source_query,
            fallback_project_id=fallback_project_id,
        )
        if not added and _meta_missing_scope_fields(meta):
            skipped_missing_scope_meta += 1
    return skipped_missing_scope_meta


def _allowed_project_ids(scope_node_id: str, filter_project_id: str) -> list[str]:
    project_ids = collection_project_ids_for_scope(scope_node_id)
    chosen = _clean(filter_project_id)
    if not chosen:
        return project_ids
    if chosen in project_ids:
        return [chosen]
    from local_rag.org.isolation import OrgIsolationError

    raise OrgIsolationError(
        f"Collection {chosen!r} is outside the selected organization scope.",
    )


def _chroma_where_for_scope(filters: ExplorerFilters) -> dict[str, Any] | None:
    return build_chroma_where(
        filter_source=_clean(filters.filter_source) or None,
        filter_doc_type=_clean(filters.filter_doc_type) or None,
        filter_team=_clean(filters.filter_team) or None,
        filter_doc_year=_clean(filters.filter_doc_year) or None,
        filter_corpus_type=_clean(filters.filter_corpus_type) or None,
        filter_business_unit=_clean(filters.filter_business_unit) or None,
        # Explorer scans one collection per project; do not require project_id
        # metadata because legacy ingests may not include it.
        project_scope=None,
    )


def _meta_matches_explorer_filters(meta: dict[str, Any] | None, filters: ExplorerFilters) -> bool:
    row = dict(meta or {})
    checks = (
        ("source", filters.filter_source),
        ("type", filters.filter_doc_type),
        ("team", filters.filter_team),
        ("doc_year", filters.filter_doc_year),
        ("corpus_type", filters.filter_corpus_type),
        ("business_unit", filters.filter_business_unit),
    )
    for field, expected in checks:
        wanted = _clean(expected)
        if wanted and _clean(row.get(field)) != wanted:
            return False
    return True


def _scan_dense_grouped_rows(
    *,
    store: Any,
    org_id: str,
    filters: ExplorerFilters,
    project_names: dict[str, str],
    fallback_project_id: str,
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    skipped_missing_scope_meta = 0
    source_q = _clean(filters.filter_source_query).lower()
    for _ids, _docs, metas in store.iter_all_chunks(org_id=org_id):
        filtered = [m for m in metas if isinstance(m, dict) and _meta_matches_explorer_filters(m, filters)]
        skipped_missing_scope_meta += _process_meta_batch(
            metas=filtered,
            grouped=grouped,
            project_names=project_names,
            source_query=source_q,
            fallback_project_id=fallback_project_id,
        )
    if skipped_missing_scope_meta:
        log.warning(
            "Explorer skipped %s dense chunk metadata rows missing project_id/source.",
            skipped_missing_scope_meta,
        )
    return list(grouped.values())


def _scoped_grouped_rows(scope_node_id: str, filters: ExplorerFilters) -> list[dict[str, Any]] | None:
    project_ids = _allowed_project_ids(scope_node_id, filters.filter_project_id)
    if not project_ids:
        return None
    org_id = _org_id_from_scope(scope_node_id, project_ids)
    if not org_id:
        return None
    project_names = _project_name_map(project_ids)
    source_query = filters.filter_source_query
    merged: list[dict[str, Any]] = []
    for project_id in project_ids:
        proj_org, _ = resolve_project_org_context(project_id)
        if proj_org and proj_org != org_id:
            log.warning(
                "[security] Explorer skipped cross-org project project_id=%s expected_org=%s actual_org=%s",
                project_id,
                org_id,
                proj_org,
            )
            continue
        use_org = proj_org or org_id
        if not use_org:
            continue
        backend, coll_name, _index = resolve_project_index(project_id)
        if backend in {"pgvector", "qdrant"}:
            store = open_dense_store_for_project(backend, collection=coll_name, org_id=use_org)
            if store is None:
                continue
            merged.extend(
                _scan_dense_grouped_rows(
                    store=store,
                    org_id=use_org,
                    filters=filters,
                    project_names=project_names,
                    fallback_project_id=project_id,
                ),
            )
            continue
        try:
            collection = _open_project_collection(use_org, project_id)
        except NotFoundError:
            continue
        where = _chroma_where_for_scope(filters)
        merged.extend(
            _scan_grouped_rows(
                collection=collection,
                where=where,
                project_names=project_names,
                source_query=source_query,
                fallback_project_id=project_id,
            ),
        )
    return merged


def list_scope_documents(request: ExplorerListRequest) -> dict[str, Any]:
    rows = _scoped_grouped_rows(request.scope_node_id, request.filters)
    if rows is None:
        return _empty_list_payload(request.scope_node_id, request.page, request.page_size)
    ordered = _sorted_rows(rows, sort_by=request.sort_by, sort_order=request.sort_order)
    page_num, page_len = _normalized_page(request.page, request.page_size)
    start = (page_num - 1) * page_len
    end = start + page_len
    return {
        "scope_node_id": request.scope_node_id,
        "page": page_num,
        "page_size": page_len,
        "total": len(ordered),
        "items": ordered[start:end],
    }


def list_scope_facets(*, scope_node_id: str, filters: ExplorerFilters) -> dict[str, Any]:
    rows = _scoped_grouped_rows(scope_node_id, filters)
    if rows is None:
        return _empty_facets_payload(scope_node_id)
    return {"scope_node_id": scope_node_id, "facets": _facet_counts(rows)}


def _remove_staged_upload(project_id: str, source: str) -> bool:
    from local_rag.project.context import project_uploads_dir

    staged = project_uploads_dir(project_id) / source
    if not staged.is_file():
        return False
    staged.unlink()
    return True


def _rebuild_project_bm25(collection: Any, org_id: str, project_id: str) -> None:
    from local_rag.index.bm25_store import rebuild_bm25_from_collection

    rebuild_bm25_from_collection(
        collection,
        db_path=ensure_project_bm25_dir(org_id, project_id),
    )


def _parse_delete_scope_args(project_id: str, source: str) -> tuple[str, str]:
    pid = _clean(project_id)
    src = _clean(source)
    if not pid or not src:
        raise ValueError("project_id and source are required.")
    return pid, src


def _delete_chunks_for_source(org_id: str, project_id: str, source: str) -> int:
    backend, coll_name, _index = resolve_project_index(project_id)
    if backend in {"pgvector", "qdrant"}:
        from local_rag.index.bm25_store import rebuild_bm25_from_dense_store

        store = open_dense_store_for_project(backend, collection=coll_name, org_id=org_id)
        if store is None:
            raise ValueError("Organization index not found.")
        deleted = int(store.delete_by_source(source, org_id=org_id))
        if deleted <= 0:
            raise ValueError(f"Document not found in index: {source}")
        rebuild_bm25_from_dense_store(
            store,
            db_path=ensure_project_bm25_dir(org_id, project_id),
            org_id=org_id,
        )
        deleted_count = deleted
    else:
        try:
            collection = _open_project_collection(org_id, project_id)
        except NotFoundError as exc:
            raise ValueError("Organization index not found.") from exc
        batch = collection.get(where={"source": {"$eq": source}}, include=[])
        chunk_ids = list(batch.get("ids") or [])
        if not chunk_ids:
            raise ValueError(f"Document not found in index: {source}")
        collection.delete(ids=chunk_ids)
        _rebuild_project_bm25(collection, org_id, project_id)
        deleted_count = len(chunk_ids)
    from local_rag.index.cache_invalidation import invalidate_kb_caches
    from local_rag.security.erasure_audit import log_erasure_event
    from local_rag.security.request_principal import get_request_principal
    from local_rag.vectorstore.revision import bump_kb_revision_marker

    bump_kb_revision_marker()
    invalidate_kb_caches(project_id=project_id)
    actor = get_request_principal()
    log_erasure_event(
        org_id=org_id,
        project_id=project_id,
        source=source,
        deleted_chunks=deleted_count,
        actor=actor.user_id if actor is not None else None,
    )
    return deleted_count


def delete_scope_document(
    *,
    org_id: str,
    project_id: str,
    source: str,
    remove_upload: bool = False,
) -> dict[str, Any]:
    """Remove indexed chunks for a document; optionally delete the staged upload file."""
    from local_rag.org.isolation import assert_project_in_org

    pid, src = _parse_delete_scope_args(project_id, source)
    ws = load_workspace()
    if ws.organization_by_id(org_id) is not None:
        assert_project_in_org(pid, org_id)
    deleted_chunks = _delete_chunks_for_source(org_id, pid, src)
    removed_upload = remove_upload and _remove_staged_upload(pid, src)
    return {
        "org_id": org_id,
        "project_id": pid,
        "source": src,
        "deleted_chunks": deleted_chunks,
        "removed_upload": removed_upload,
    }
