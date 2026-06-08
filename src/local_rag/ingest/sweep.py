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


def _orphans_in_scan_page(
    ids: list[str],
    metas: list[dict],
    allowed: set[str],
) -> tuple[list[str], set[str]]:
    to_delete: list[str] = []
    swept_sources: set[str] = set()
    for chunk_id, meta in zip(ids, metas):
        source = (meta or {}).get("source")
        if source and str(source) not in allowed:
            to_delete.append(chunk_id)
            swept_sources.add(str(source))
    return to_delete, swept_sources


def _scan_orphan_ids(collection, allowed: set[str]) -> tuple[list[str], set[str]]:
    to_delete: list[str] = []
    swept_sources: set[str] = set()
    offset = 0
    while True:
        try:
            row = collection.get(
                include=["metadatas"],
                limit=_SWEEP_PAGE_SIZE,
                offset=offset,
            )
        except Exception as exc:
            log.warning("sweep_removed_sources: collection scan failed: %s", exc)
            break
        ids = list(row.get("ids") or [])
        metas = list(row.get("metadatas") or [])
        if not ids:
            break
        page_delete, page_sources = _orphans_in_scan_page(ids, metas, allowed)
        to_delete.extend(page_delete)
        swept_sources.update(page_sources)
        if len(ids) < _SWEEP_PAGE_SIZE:
            break
        offset += len(ids)
    return to_delete, swept_sources


def sweep_removed_sources(
    collection,
    active_source_keys: set[str],
) -> tuple[int, list[str], set[str]]:
    """
    Delete chunks whose ``metadata.source`` is not in ``active_source_keys``.

    Returns:
        (deleted_count, deleted_chunk_ids, swept_source_keys)
    """
    if not active_source_keys:
        return 0, [], set()
    allowed = _allowed_keys(active_source_keys)
    to_delete, swept_sources = _scan_orphan_ids(collection, allowed)
    if to_delete:
        collection.delete(ids=to_delete)
        log.info("sweep_removed_sources: removed %s orphan chunk(s)", len(to_delete))
    return len(to_delete), to_delete, swept_sources
