"""Cross-source lookups by file content hash (``doc_hash`` metadata)."""

from __future__ import annotations

from local_rag.logger import log

_SWEEP_PAGE_SIZE = 5000


def indexed_sources_for_doc_hash(
    collection_or_store,
    doc_hash: str,
    *,
    org_id: str | None = None,
    project_id: str | None = None,
    exclude_source: str | None = None,
) -> list[str]:
    """Return distinct ``metadata.source`` values that already carry ``doc_hash``."""
    if not doc_hash:
        return []
    if org_id and project_id:
        from local_rag.db.ingest_document_store import list_active_by_doc_hash

        indexed_rows = list_active_by_doc_hash(
            org_id,
            project_id,
            doc_hash,
            exclude_source=exclude_source,
        )
        if indexed_rows:
            return sorted({row.source_key for row in indexed_rows if row.source_key})
    if hasattr(collection_or_store, "get"):
        return _chroma_sources_for_doc_hash(
            collection_or_store,
            doc_hash,
            org_id=org_id,
            project_id=project_id,
            exclude_source=exclude_source,
        )
    return _store_sources_for_doc_hash(
        collection_or_store,
        doc_hash,
        org_id=org_id,
        project_id=project_id,
        exclude_source=exclude_source,
    )


def _chroma_sources_for_doc_hash(
    collection,
    doc_hash: str,
    *,
    org_id: str | None,
    project_id: str | None,
    exclude_source: str | None,
) -> list[str]:
    clauses: list[dict] = [{"doc_hash": {"$eq": doc_hash}}]
    if org_id:
        clauses.append({"org_id": {"$eq": org_id}})
    if project_id:
        clauses.append({"project_id": {"$eq": project_id}})
    where = clauses[0] if len(clauses) == 1 else {"$and": clauses}
    try:
        row = collection.get(where=where, include=["metadatas"])
    except Exception as exc:
        log.warning("indexed_sources_for_doc_hash failed: %s", exc)
        return []
    sources: list[str] = []
    seen: set[str] = set()
    for meta in row.get("metadatas") or []:
        src = str((meta or {}).get("source", "") or "")
        if not src or src == exclude_source or src in seen:
            continue
        seen.add(src)
        sources.append(src)
    return sorted(sources)


def _store_meta_matches_doc_hash(
    item: dict,
    doc_hash: str,
    *,
    org_id: str | None,
    project_id: str | None,
) -> bool:
    if str(item.get("doc_hash", "") or "") != doc_hash:
        return False
    if org_id and item.get("org_id") != org_id:
        return False
    return not (project_id and item.get("project_id") != project_id)


def _collect_unique_source(
    src: str,
    *,
    exclude_source: str | None,
    seen: set[str],
    sources: list[str],
) -> None:
    if not src or src == exclude_source or src in seen:
        return
    seen.add(src)
    sources.append(src)


def _store_sources_for_doc_hash(
    store,
    doc_hash: str,
    *,
    org_id: str | None,
    project_id: str | None,
    exclude_source: str | None,
) -> list[str]:
    if not hasattr(store, "iter_all_chunks"):
        return []
    sources: list[str] = []
    seen: set[str] = set()
    for _ids, _docs, metas in store.iter_all_chunks(
        org_id=org_id,
        batch_size=_SWEEP_PAGE_SIZE,
    ):
        for meta in metas:
            item = meta or {}
            if not _store_meta_matches_doc_hash(item, doc_hash, org_id=org_id, project_id=project_id):
                continue
            src = str(item.get("source", "") or "")
            _collect_unique_source(src, exclude_source=exclude_source, seen=seen, sources=sources)
    return sorted(sources)


def doc_hash_duplicate_warning(source_key: str, existing_sources: list[str]) -> str | None:
    """Build a user-visible warning when identical bytes are indexed under another name."""
    if not existing_sources:
        return None
    others = ", ".join(existing_sources)
    return (
        f"Warning: {source_key}: identical content already indexed as {others} "
        "(filename or path changed)"
    )
