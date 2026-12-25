"""Qdrant dense store adapter."""

from __future__ import annotations

import os
from typing import Any

from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.dense.qdrant_client_helpers import (
    build_qdrant_client,
    chunk_id_from_qdrant_payload,
    merge_org_into_qdrant_filter,
    org_scroll_filter,
    qdrant_point_id,
    resolve_qdrant_org_id,
)
from local_rag.index.engines._helpers import payload_org_id
from local_rag.index.filters import IndexFilter
from local_rag.index.bm25_store import decode_stored_hit
from local_rag.index.parent_child import search_result_from_stored_hit
from local_rag.index.types import SearchResult
from local_rag.index.vector_validation import (
    validate_parallel_lengths,
    validate_vector,
    validate_vector_batch,
)
from local_rag.ingest.source_key import source_lookup_keys
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError
from local_rag.runtime_config.access import active_rag_config


def _collect_scrolled_points(
    client: Any,
    collection: str,
    scroll_filter: Any,
    seen: set[str],
) -> tuple[list[str], list[dict]]:
    all_ids: list[str] = []
    all_metas: list[dict] = []
    next_offset = None
    while True:
        points, next_offset = client.scroll(
            collection_name=collection,
            scroll_filter=scroll_filter,
            limit=5000,
            offset=next_offset,
            with_payload=True,
        )
        if not points:
            break
        for point in points:
            payload = point.payload or {}
            point_id = chunk_id_from_qdrant_payload(point.id, payload)
            if point_id in seen:
                continue
            seen.add(point_id)
            all_ids.append(point_id)
            all_metas.append({
                key: value for key, value in payload.items() if key not in {"text", "chunk_id"}
            })
        if next_offset is None:
            break
    return all_ids, all_metas


def _qdrant_url(*, org_id: str | None = None) -> str:
    from local_rag.db.vector_db_catalog_resolve import resolve_qdrant_url_from_catalog

    catalog_url = resolve_qdrant_url_from_catalog(org_id)
    if catalog_url:
        return catalog_url
    from local_rag.runtime_config.state import get_request_manifest

    manifest = get_request_manifest()
    if manifest is not None:
        index = getattr(manifest, "index", None)
        if isinstance(index, dict):
            connection = index.get("connection") or {}
            if isinstance(connection, dict):
                url_env = str(connection.get("url_env") or "QDRANT_URL")
                return os.getenv(url_env, "").strip()
    return os.getenv("QDRANT_URL", "").strip()


def _collection_name(*, org_id: str | None = None) -> str:
    from local_rag.db.vector_db_catalog_resolve import resolve_qdrant_collection_from_catalog

    catalog_collection = resolve_qdrant_collection_from_catalog(org_id)
    if catalog_collection:
        return catalog_collection
    cfg = active_rag_config()
    from local_rag.runtime_config.state import get_request_manifest

    manifest = get_request_manifest()
    if manifest is not None:
        index = getattr(manifest, "index", None)
        if isinstance(index, dict) and index.get("collection"):
            return str(index["collection"])
    return os.getenv("QDRANT_COLLECTION", cfg.active_collection_name()).strip()


class QdrantDenseStore:
    """Dense vectors in Qdrant with flat payload metadata."""

    def __init__(self, *, url: str, collection: str, embedding_model: str) -> None:
        self._url = url
        self._collection = collection
        self._embedding_model = embedding_model
        self._client: Any = None
        self._dimension: int | None = None

    @classmethod
    def from_runtime_config(
        cls,
        *,
        catalog_row=None,
        org_id: str | None = None,
    ) -> QdrantDenseStore:
        from local_rag.org.context import get_active_org_id

        oid = (org_id or "").strip() or get_active_org_id()
        cfg = active_rag_config()
        if catalog_row is not None:
            url = (catalog_row.endpoint or "").strip() or _qdrant_url(org_id=oid)
            collection = (catalog_row.collection_name or "").strip() or _collection_name(org_id=oid)
            store = cls(url=url, collection=collection, embedding_model=cfg.models.embedding_model)
            store._catalog_org_id = oid
            return store
        store = cls(
            url=_qdrant_url(org_id=oid),
            collection=_collection_name(org_id=oid),
            embedding_model=cfg.models.embedding_model,
        )
        if oid:
            store._catalog_org_id = oid
        return store

    def _client_instance(self) -> Any:
        if self._client is not None:
            return self._client
        from local_rag.org.context import get_active_org_id

        oid = getattr(self, "_catalog_org_id", None) or get_active_org_id()
        self._client = build_qdrant_client(url=self._url, org_id=oid)
        return self._client

    def _embedding_provider(self):
        from local_rag.providers.factory import build_embedding_provider_for_model

        return build_embedding_provider_for_model(self._embedding_model)

    def is_ready(self) -> bool:
        if not self._url:
            return False
        try:
            client = self._client_instance()
            client.get_collection(self._collection)
            return True
        except Exception as exc:
            log.warning("[qdrant] is_ready check failed: %s", exc)
            return False

    def count(self, *, org_id: str | None = None) -> int:
        oid = resolve_qdrant_org_id(org_id=org_id, operation="count")
        client = self._client_instance()
        result = client.count(
            collection_name=self._collection,
            count_filter=org_scroll_filter(oid),
            exact=True,
        )
        return int(getattr(result, "count", 0) or 0)

    def iter_all_chunks(self, *, org_id: str | None = None, batch_size: int = 5000):
        oid = resolve_qdrant_org_id(org_id=org_id, operation="iter_all_chunks")
        capped = max(1, int(batch_size))
        client = self._client_instance()
        scroll_filter = org_scroll_filter(oid)
        next_offset = None
        while True:
            points, next_offset = client.scroll(
                collection_name=self._collection,
                scroll_filter=scroll_filter,
                limit=capped,
                offset=next_offset,
                with_payload=True,
            )
            if not points:
                break
            ids: list[str] = []
            docs: list[str] = []
            metas: list[dict] = []
            for point in points:
                payload = point.payload or {}
                ids.append(chunk_id_from_qdrant_payload(point.id, payload))
                docs.append(str(payload.get("text", "")))
                metas.append({k: v for k, v in payload.items() if k not in {"text", "chunk_id"}})
            yield ids, docs, metas
            if next_offset is None:
                break

    def get_chunks_for_source(
        self,
        source: str,
        *,
        org_id: str | None = None,
    ) -> tuple[list[str], list[dict]]:
        from qdrant_client.http import models

        oid = resolve_qdrant_org_id(org_id=org_id, operation="get_chunks_for_source")
        client = self._client_instance()
        all_ids: list[str] = []
        all_metas: list[dict] = []
        seen: set[str] = set()
        for lookup in source_lookup_keys(source):
            scroll_filter = models.Filter(
                must=[
                    models.FieldCondition(key="org_id", match=models.MatchValue(value=oid)),
                    models.FieldCondition(key="source", match=models.MatchValue(value=lookup)),
                ]
            )
            chunk_ids, chunk_metas = _collect_scrolled_points(
                client,
                self._collection,
                scroll_filter,
                seen,
            )
            all_ids.extend(chunk_ids)
            all_metas.extend(chunk_metas)
        return all_ids, all_metas

    def upsert_batch(
        self,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict],
    ) -> None:
        if not documents and not ids and not metadatas:
            return
        validate_parallel_lengths(ids=ids, documents=documents, metadatas=metadatas)
        from qdrant_client.http import models

        coerced_payloads: list[dict[str, Any]] = []
        batch_org_id = ""
        for meta in metadatas:
            payload = coerce_metadata_row(meta)
            row_org_id = payload_org_id(payload)
            if not batch_org_id:
                batch_org_id = row_org_id
            elif row_org_id != batch_org_id:
                raise OrgIsolationError("cross-org upsert blocked in qdrant dense store batch")
            payload["org_id"] = row_org_id
            if self._embedding_model and not payload.get("embedding_model"):
                payload["embedding_model"] = self._embedding_model
            coerced_payloads.append(payload)

        provider = self._embedding_provider()
        raw_vectors = provider.embed_documents(documents)
        validate_parallel_lengths(ids=ids, vectors=raw_vectors)
        vectors, dim = validate_vector_batch(raw_vectors, expected_dim=self._dimension)
        if self._dimension is None and dim > 0:
            self._dimension = dim

        client = self._client_instance()
        from local_rag.index.dense.qdrant_client_helpers import ensure_qdrant_payload_indexes
        from local_rag.index.legacy_metadata import repair_qdrant_collection

        ensure_qdrant_payload_indexes(client, self._collection)
        repair_qdrant_collection(client, self._collection)
        points = []
        for chunk_id, doc, payload, vector in zip(ids, documents, coerced_payloads, vectors):
            payload["chunk_id"] = str(chunk_id)
            payload["text"] = doc
            points.append(models.PointStruct(id=qdrant_point_id(str(chunk_id)), vector=vector, payload=payload))
        client.upsert(collection_name=self._collection, points=points)

    def update_metadatas_batch(
        self,
        ids: list[str],
        metadatas: list[dict],
        *,
        org_id: str | None = None,
    ) -> int:
        if not ids and not metadatas:
            return 0
        validate_parallel_lengths(ids=ids, metadatas=metadatas)
        from qdrant_client.http import models

        oid = resolve_qdrant_org_id(org_id=org_id, operation="update_metadatas_batch")
        prepared: list[tuple[str, dict[str, Any]]] = []
        for chunk_id, meta in zip(ids, metadatas):
            payload = coerce_metadata_row(meta)
            row_org_id = payload_org_id(payload)
            if row_org_id != oid:
                raise OrgIsolationError("cross-org metadata update blocked in qdrant dense store")
            payload["org_id"] = oid
            payload["chunk_id"] = str(chunk_id)
            prepared.append((str(chunk_id), payload))
        client = self._client_instance()
        updated = 0
        for chunk_id, payload in prepared:
            scoped_selector = models.Filter(
                must=[
                    models.FieldCondition(key="org_id", match=models.MatchValue(value=oid)),
                    models.HasIdCondition(has_id=[qdrant_point_id(chunk_id)]),
                ]
            )
            client.set_payload(
                collection_name=self._collection,
                payload=payload,
                points=scoped_selector,
            )
            updated += 1
        return updated

    def delete_by_ids(self, ids: list[str], *, org_id: str | None = None) -> None:
        if not ids:
            return
        from qdrant_client.http import models

        oid = resolve_qdrant_org_id(org_id=org_id, operation="delete_by_ids")
        client = self._client_instance()
        client.delete(
            collection_name=self._collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(key="org_id", match=models.MatchValue(value=oid)),
                        models.HasIdCondition(has_id=[qdrant_point_id(str(item)) for item in ids]),
                    ]
                )
            ),
        )

    def delete_by_source(self, source: str, *, org_id: str | None = None) -> int:
        oid = resolve_qdrant_org_id(org_id=org_id, operation="delete_by_source")
        from qdrant_client.http import models

        before = self.count(org_id=oid)
        client = self._client_instance()
        client.delete(
            collection_name=self._collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(key="org_id", match=models.MatchValue(value=oid)),
                        models.FieldCondition(key="source", match=models.MatchValue(value=source)),
                    ]
                )
            ),
        )
        after = self.count(org_id=oid)
        return max(0, before - after)

    def wipe_collection(self, *, org_id: str | None = None) -> int:
        """Delete all points for the active collection and org scope."""
        oid = resolve_qdrant_org_id(org_id=org_id, operation="wipe_collection")
        from qdrant_client.http import models

        before = self.count(org_id=oid)
        client = self._client_instance()
        client.delete(
            collection_name=self._collection,
            points_selector=models.FilterSelector(filter=org_scroll_filter(oid)),
        )
        after = self.count(org_id=oid)
        return max(0, before - after)

    def query_by_text(
        self,
        query: str,
        top_k: int,
        filters: IndexFilter = None,
        *,
        org_id: str | None = None,
    ) -> list[SearchResult]:
        oid = resolve_qdrant_org_id(org_id=org_id, filters=filters, operation="query_by_text")
        if top_k <= 0:
            return []
        q_filter = merge_org_into_qdrant_filter(oid, filters)
        provider = self._embedding_provider()
        vector = validate_vector(provider.embed_query(query), label="query embedding")
        client = self._client_instance()
        from local_rag.index.dense.qdrant_client_helpers import ensure_qdrant_payload_indexes
        from local_rag.index.legacy_metadata import repair_qdrant_collection

        ensure_qdrant_payload_indexes(client, self._collection)
        repair_qdrant_collection(client, self._collection)
        response = client.query_points(
            collection_name=self._collection,
            query=vector,
            query_filter=q_filter,
            limit=top_k,
            with_payload=True,
        )
        hits: list[SearchResult] = []
        for point in response.points:
            payload = point.payload or {}
            raw_doc = str(payload.get("text", ""))
            raw_meta = {k: v for k, v in payload.items() if k not in {"text", "chunk_id"}}
            doc, meta = decode_stored_hit(raw_doc, raw_meta)
            clamped = max(0.0, min(1.0, float(point.score or 0.0)))
            hits.append(search_result_from_stored_hit(
                doc,
                meta,
                chunk_id=chunk_id_from_qdrant_payload(point.id, payload),
                vector_score=round(clamped, 4),
            ))
        return hits
