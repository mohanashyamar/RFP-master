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
    """Yield (ids, documents, metadatas) pages from a dense store."""
    capped = max(1, int(batch_size))
    if hasattr(store, "iter_all_chunks"):
        yield from store.iter_all_chunks(org_id=org_id, batch_size=capped)
        return
    collection = getattr(store, "_collection", None)
    if collection is None:
        return
    oid = (org_id or "").strip()
    offset = 0
    while True:
        kwargs: dict[str, Any] = {
            "include": ["documents", "metadatas"],
            "limit": capped,
            "offset": offset,
        }
        if oid:
            kwargs["where"] = {"org_id": {"$eq": oid}}
        batch = collection.get(**kwargs)
        batch_ids = list(batch.get("ids") or [])
        if not batch_ids:
            break
        yield (
            batch_ids,
            list(batch.get("documents") or []),
            list(batch.get("metadatas") or []),
        )
        if len(batch_ids) < capped:
            break
        offset += len(batch_ids)
