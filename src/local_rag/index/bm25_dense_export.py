"""Export dense-store chunks for BM25 sidecar rebuild."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any


def iter_dense_store_chunks(
    store: Any,
    *,
    org_id: str | None = None,
    batch_size: int = 5000,
) -> Iterator[tuple[list[str], list[str], list[dict]]]:
    """Yield ``(ids, documents, metadatas)`` pages from a dense store."""
    if hasattr(store, "iter_all_chunks"):
        yield from store.iter_all_chunks(org_id=org_id, batch_size=batch_size)
        return
    collection = getattr(store, "_collection", None)
    if collection is None:
        return
    offset = 0
    while True:
        batch = collection.get(
            include=["documents", "metadatas"],
            limit=batch_size,
            offset=offset,
        )
        batch_ids = list(batch.get("ids") or [])
        if not batch_ids:
            break
        yield (
            batch_ids,
            list(batch.get("documents") or []),
            list(batch.get("metadatas") or []),
        )
        if len(batch_ids) < batch_size:
            break
        offset += len(batch_ids)
