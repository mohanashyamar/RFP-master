"""Organization document explorer helpers (filter-first, paginated)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

import chromadb
from chromadb.errors import NotFoundError

from local_rag.index.chroma_filters import build_chroma_where
from local_rag.org.storage import (
    ensure_project_bm25_dir,
    org_database,
    org_tenant,
    org_vector_db_path,
    project_collection_name,
    resolve_project_org_context,
    resolve_vector_index_for_project,
)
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


def _chroma_client_for_org(org_id: str):
    from local_rag.vectorstore.chroma_client import create_chroma_client

    return create_chroma_client(
        path=str(org_vector_db_path(org_id)),
        tenant=org_tenant(org_id),
        database=org_database(org_id),
    )


def _open_project_collection(org_id: str, project_id: str):
    client = _chroma_client_for_org(org_id)
    manifest = load_manifest(project_id)
    index = resolve_vector_index_for_project(
        project_id,
        manifest.index if manifest else None,
    )
    coll_name = str(index.get("collection", project_collection_name(project_id)))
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
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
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
        for meta in metas:
            _apply_grouped_row(
                grouped=grouped,
                meta=meta,
                project_names=project_names,
                source_query=source_q,
            )
        if len(ids) < _DEFAULT_BATCH_SIZE:
            break
        offset += len(ids)
    return list(grouped.values())


def _apply_grouped_row(
    *,
    grouped: dict[tuple[str, str], dict[str, Any]],
    meta: dict[str, Any] | None,
    project_names: dict[str, str],
    source_query: str,
) -> None:
    row = dict(meta or {})
    project_id = _clean(row.get("project_id"))
    source = _clean(row.get("source"))
    if not project_id or not source:
        return
    if source_query and source_query not in source.lower():
        return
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


def _allowed_project_ids(scope_node_id: str, filter_project_id: str) -> list[str]:
    project_ids = collection_project_ids_for_scope(scope_node_id)
    chosen = _clean(filter_project_id)
    if not chosen:
        return project_ids
    return [pid for pid in project_ids if pid == chosen]


def _chroma_where_for_scope(project_ids: list[str], filters: ExplorerFilters) -> dict[str, Any] | None:
    return build_chroma_where(
        filter_source=_clean(filters.filter_source) or None,
        filter_doc_type=_clean(filters.filter_doc_type) or None,
        filter_team=_clean(filters.filter_team) or None,
        filter_doc_year=_clean(filters.filter_doc_year) or None,
        filter_corpus_type=_clean(filters.filter_corpus_type) or None,
        filter_business_unit=_clean(filters.filter_business_unit) or None,
        project_ids=project_ids,
    )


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
        try:
            collection = _open_project_collection(org_id, project_id)
        except NotFoundError:
            continue
        where = _chroma_where_for_scope([project_id], filters)
        merged.extend(
            _scan_grouped_rows(
                collection=collection,
                where=where,
                project_names=project_names,
                source_query=source_query,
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
    return len(chunk_ids)


def delete_scope_document(
    *,
    org_id: str,
    project_id: str,
    source: str,
    remove_upload: bool = False,
) -> dict[str, Any]:
    """Remove indexed chunks for a document; optionally delete the staged upload file."""
    pid, src = _parse_delete_scope_args(project_id, source)
    deleted_chunks = _delete_chunks_for_source(org_id, pid, src)
    removed_upload = remove_upload and _remove_staged_upload(pid, src)
    return {
        "org_id": org_id,
        "project_id": pid,
        "source": src,
        "deleted_chunks": deleted_chunks,
        "removed_upload": removed_upload,
    }
