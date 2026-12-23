"""Normalize legacy chunk metadata written before list and lowercase rules."""

from __future__ import annotations

from typing import Any

from local_rag.index.chunk_schema import normalize_document_type, split_absent_in_values

_REPAIRED: set[str] = set()


def normalize_legacy_metadata(raw: dict[str, Any]) -> dict[str, Any]:
    """Return metadata with lowercase ``type`` and list-valued ``absent_in``."""
    row = dict(raw)
    doc_type = row.get("type")
    if isinstance(doc_type, str) and doc_type:
        row["type"] = normalize_document_type(doc_type)
    absent = row.get("absent_in")
    if isinstance(absent, str) and absent.strip():
        row["absent_in"] = split_absent_in_values(absent)
    return row


def metadata_needs_repair(raw: dict[str, Any] | None) -> bool:
    if not raw:
        return False
    doc_type = raw.get("type")
    if isinstance(doc_type, str) and doc_type != doc_type.lower():
        return True
    return isinstance(raw.get("absent_in"), str)


def _repair_chroma_batch(collection: Any, ids: list[str], metas: list[Any]) -> None:
    if len(metas) != len(ids):
        raise ValueError("Chroma metadata repair received mismatched ids and metadatas.")
    update_ids: list[str] = []
    update_metas: list[dict[str, Any]] = []
    for chunk_id, meta in zip(ids, metas, strict=True):
        row = dict(meta or {})
        if not metadata_needs_repair(row):
            continue
        update_ids.append(str(chunk_id))
        update_metas.append(normalize_legacy_metadata(row))
    if update_ids:
        collection.update(ids=update_ids, metadatas=update_metas)


def repair_chroma_collection(collection: Any, *, cache_key: str) -> None:
    """Rewrite legacy Chroma metadata once per process for this collection."""
    if cache_key in _REPAIRED:
        return
    offset = 0
    while True:
        batch = collection.get(limit=200, offset=offset, include=["metadatas"])
        ids = [str(chunk_id) for chunk_id in (batch.get("ids") or [])]
        if not ids:
            break
        _repair_chroma_batch(collection, ids, list(batch.get("metadatas") or []))
        if len(ids) < 200:
            break
        offset += len(ids)
    _REPAIRED.add(cache_key)


def repair_qdrant_collection(client: Any, collection_name: str) -> None:
    """Rewrite legacy Qdrant payload metadata once per process."""
    cache_key = f"qdrant:{collection_name}"
    if cache_key in _REPAIRED:
        return
    offset = None
    while True:
        points, offset = client.scroll(
            collection_name=collection_name,
            limit=200,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        for point in points or []:
            payload = dict(point.payload or {})
            if not metadata_needs_repair(payload):
                continue
            normalized = normalize_legacy_metadata(payload)
            patch = {
                key: normalized[key]
                for key in ("type", "absent_in")
                if key in normalized
            }
            client.set_payload(
                collection_name=collection_name,
                payload=patch,
                points=[point.id],
            )
        if offset is None or not points:
            break
    _REPAIRED.add(cache_key)


def reset_legacy_repair_cache() -> None:
    _REPAIRED.clear()
