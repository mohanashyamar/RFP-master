"""Optional removal of chunks for sources not present in the current ingest batch."""

from __future__ import annotations

from local_rag.ingest.source_key import source_lookup_keys
from local_rag.logger import log

_SWEEP_PAGE_SIZE = 5000


def _allowed_keys(active_source_keys: set[str]) -> set[str]:
    allowed: set[str] = set()
    for key in active_source_keys:
        allowed.update(source_lookup_keys(key))
    return allowed


def _meta_in_scope(
    meta: dict | None,
    *,
    org_id: str | None,
    project_id: str | None,
) -> bool:
    if not org_id and not project_id:
        return True
    meta = meta or {}
    if org_id and str(meta.get("org_id") or "") != str(org_id):
        return False
    if project_id and str(meta.get("project_id") or "") != str(project_id):
        return False
    return True


def _sweep_scope_where(*, org_id: str | None, project_id: str | None) -> dict | None:
    if not org_id and not project_id:
        return None
    from local_rag.index.chroma_filters import build_chroma_where

    return build_chroma_where(org_id=org_id, project_scope=project_id)


def _orphans_in_scan_page(
    ids: list[str],
    metas: list[dict],
    allowed: set[str],
    *,
    org_id: str | None = None,
    project_id: str | None = None,
) -> tuple[list[str], set[str]]:
    to_delete: list[str] = []
    swept_sources: set[str] = set()
    for chunk_id, meta in zip(ids, metas):
        if not _meta_in_scope(meta, org_id=org_id, project_id=project_id):
            continue
        source = (meta or {}).get("source")
        if source and str(source) not in allowed:
            to_delete.append(chunk_id)
            swept_sources.add(str(source))
    return to_delete, swept_sources


def _scan_orphan_ids(
    collection,
    allowed: set[str],
    *,
    org_id: str | None = None,
    project_id: str | None = None,
) -> tuple[list[str], set[str]]:
    to_delete: list[str] = []
    swept_sources: set[str] = set()
    where = _sweep_scope_where(org_id=org_id, project_id=project_id)
    offset = 0
    while True:
        try:
            kwargs: dict = {
                "include": ["metadatas"],
                "limit": _SWEEP_PAGE_SIZE,
                "offset": offset,
            }
            if where is not None:
                kwargs["where"] = where
            row = collection.get(**kwargs)
        except Exception as exc:
            log.warning("sweep_removed_sources: collection scan failed: %s", exc)
            break
        ids = list(row.get("ids") or [])
        metas = list(row.get("metadatas") or [])
        if not ids:
            break
        page_delete, page_sources = _orphans_in_scan_page(
            ids,
            metas,
            allowed,
            org_id=org_id,
            project_id=project_id,
        )
        to_delete.extend(page_delete)
        swept_sources.update(page_sources)
        if len(ids) < _SWEEP_PAGE_SIZE:
            break
        offset += len(ids)
    return to_delete, swept_sources


def sweep_removed_sources_store(
    store,
    active_source_keys: set[str],
    *,
    org_id: str | None = None,
    project_id: str | None = None,
) -> tuple[int, list[str], set[str]]:
    """Delete orphan chunks from a dense store implementation.

    Does not rebuild BM25; callers must invoke BM25 rebuild after sweep when hybrid search is enabled.
    """
    if not active_source_keys:
        return 0, [], set()
    allowed = _allowed_keys(active_source_keys)
    to_delete, swept_sources = _scan_orphan_ids_store(
        store,
        allowed,
        org_id=org_id,
        project_id=project_id,
    )
    if to_delete:
        store.delete_by_ids(to_delete, org_id=org_id)
        log.info("sweep_removed_sources: removed %s orphan chunk(s)", len(to_delete))
    return len(to_delete), to_delete, swept_sources


def _scan_orphan_ids_store(
    store,
    allowed: set[str],
    *,
    org_id: str | None = None,
    project_id: str | None = None,
) -> tuple[list[str], set[str]]:
    to_delete: list[str] = []
    swept_sources: set[str] = set()
    if not hasattr(store, "iter_all_chunks"):
        return to_delete, swept_sources
    for ids, _docs, metas in store.iter_all_chunks(
        org_id=org_id,
        batch_size=_SWEEP_PAGE_SIZE,
    ):
        page_delete, page_sources = _orphans_in_scan_page(
            ids,
            metas,
            allowed,
            org_id=org_id,
            project_id=project_id,
        )
        to_delete.extend(page_delete)
        swept_sources.update(page_sources)
    return to_delete, swept_sources


def sweep_removed_sources(
    collection,
    active_source_keys: set[str],
    *,
    org_id: str | None = None,
    project_id: str | None = None,
) -> tuple[int, list[str], set[str]]:
    """
    Delete chunks whose ``metadata.source`` is not in ``active_source_keys``.

    When ``org_id`` / ``project_id`` are set, only chunks in that tenant scope are
    considered for deletion.

    Returns:
        (deleted_count, deleted_chunk_ids, swept_source_keys)
    """
    if not active_source_keys:
        return 0, [], set()
    allowed = _allowed_keys(active_source_keys)
    to_delete, swept_sources = _scan_orphan_ids(
        collection,
        allowed,
        org_id=org_id,
        project_id=project_id,
    )
    if to_delete:
        collection.delete(ids=to_delete)
        log.info("sweep_removed_sources: removed %s orphan chunk(s)", len(to_delete))
    return len(to_delete), to_delete, swept_sources
