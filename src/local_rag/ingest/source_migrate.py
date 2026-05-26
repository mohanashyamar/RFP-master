"""One-time helpers to normalize legacy basename ``metadata.source`` values."""

from __future__ import annotations

from local_rag.logger import log


def normalize_source_metadata(
    collection,
    *,
    basename_to_path: dict[str, str],
    dry_run: bool = True,
) -> tuple[int, int]:
    """
    Rewrite chunk metadata when basename maps unambiguously to a relative path.

    Returns:
        (updated_count, skipped_ambiguous_count)
    """
    row = collection.get(include=["metadatas"])
    ids = list(row.get("ids") or [])
    metas = list(row.get("metadatas") or [])
    updated = 0
    skipped = 0
    for chunk_id, meta in zip(ids, metas):
        if not chunk_id or not meta:
            continue
        source = str(meta.get("source") or "")
        if "/" in source or "\\" in source:
            continue
        target = basename_to_path.get(source)
        if not target:
            skipped += 1
            continue
        if dry_run:
            updated += 1
            continue
        new_meta = dict(meta)
        new_meta["source"] = target
        collection.update(ids=[chunk_id], metadatas=[new_meta])
        updated += 1
    log.info(
        "normalize_source_metadata: updated=%s skipped=%s dry_run=%s",
        updated,
        skipped,
        dry_run,
    )
    return updated, skipped
