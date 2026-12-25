"""Qdrant VectorEngine driver."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.dense.qdrant_client_helpers import (
    build_qdrant_client,
    chunk_id_from_qdrant_payload,
    ensure_qdrant_payload_indexes,
    qdrant_point_id,
)
from local_rag.index.engines._helpers import (
    chunk_id_from_payload,
    merge_org_filter,
    payload_org_id,
    require_non_empty_org_id,
    run_with_retry,
)
from local_rag.index.filters_qdrant import translate_index_filter_to_qdrant
from local_rag.index.vector_engine import VectorEngine
from local_rag.index.vector_validation import validate_vector, validate_vector_batch
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError


def _qdrant_url(*, org_id: str | None = None) -> str:
    from local_rag.db.vector_db_catalog_resolve import resolve_qdrant_url_from_catalog

    catalog_url = resolve_qdrant_url_from_catalog(org_id)
    if catalog_url:
        return catalog_url
    return os.getenv("QDRANT_URL", "").strip()


class QdrantEngine(VectorEngine):
    """Qdrant client adapter with mandatory org_id payload filtering."""

    def __init__(self, *, url: str | None = None, org_id: str | None = None) -> None:
        self._org_id = (org_id or "").strip() or None
        self._url = url or _qdrant_url(org_id=self._org_id)
        self._client: Any = None
        self._expected_dimension: int | None = None

    def _client_instance(self) -> Any:
        if self._client is not None:
            return self._client
        if not self._url:
            raise RuntimeError("QDRANT_URL is required for Qdrant backend")
        self._client = build_qdrant_client(url=self._url, org_id=self._org_id)
        return self._client

    def is_ready(self) -> bool:
        if not self._url:
            return False
        try:
            client = self._client_instance()
            client.get_collections()
            return True
        except Exception as exc:
            log.warning("[qdrant_engine] readiness check failed error=%s", exc)
            return False

    def create_collection(self, collection_name: str, dimension: int) -> bool:
        name = (collection_name or "").strip()
        if not name:
            raise ValueError("collection_name is required")
        if dimension <= 0:
            raise ValueError("dimension must be positive")

        def _create() -> bool:
            from qdrant_client.http import models

            client = self._client_instance()
            exists = False
            for coll in client.get_collections().collections or []:
                if coll.name == name:
                    exists = True
                    break
            if not exists:
                client.create_collection(
                    collection_name=name,
                    vectors_config=models.VectorParams(
                        size=dimension,
                        distance=models.Distance.COSINE,
                    ),
                )
            ensure_qdrant_payload_indexes(client, name)
            self._expected_dimension = dimension
            log.info("[qdrant_engine] collection ready collection=%s dimension=%d", name, dimension)
            return True

        return run_with_retry("create_collection", _create, collection_name=name)

    def upsert(
        self,
        collection_name: str,
        vectors: list[list[float]],
        documents: list[str],
        payloads: list[dict[str, Any]],
    ) -> int:
        name = (collection_name or "").strip()
        if not name:
            raise ValueError("collection_name is required")
        count = len(vectors)
        if count != len(documents) or count != len(payloads):
            raise ValueError("vectors, documents, and payloads must have equal length")
        if count == 0:
            return 0
        oid = payload_org_id(payloads[0])
        for index, payload in enumerate(payloads):
            if payload_org_id(payload) != oid:
                raise OrgIsolationError(f"cross-org upsert blocked at payload index {index}")
        cleaned_vectors, dim = validate_vector_batch(vectors, expected_dim=self._expected_dimension)
        if self._expected_dimension is None and dim > 0:
            self._expected_dimension = dim

        def _upsert() -> int:
            from qdrant_client.http import models

            client = self._client_instance()
            ensure_qdrant_payload_indexes(client, name)
            points: list[Any] = []
            for index, (vector, doc, raw_payload) in enumerate(zip(cleaned_vectors, documents, payloads)):
                payload = coerce_metadata_row(dict(raw_payload))
                payload["org_id"] = oid
                payload["text"] = doc
                point_id = chunk_id_from_payload(dict(raw_payload), index=index)
                payload["chunk_id"] = point_id
                points.append(
                    models.PointStruct(id=qdrant_point_id(point_id), vector=vector, payload=payload)
                )
            client.upsert(collection_name=name, points=points)
            log.info("[qdrant_engine] upsert complete collection=%s org_id=%s rows=%d", name, oid, count)
            return count

        return run_with_retry("upsert", _upsert, collection_name=name, org_id=oid)

    def query(
        self,
        collection_name: str,
        vector: list[float],
        top_k: int,
        org_id: str,
        filter_dict: dict[str, Any],
    ) -> list[dict[str, Any]]:
        name = (collection_name or "").strip()
        if not name:
            raise ValueError("collection_name is required")
        oid = require_non_empty_org_id(org_id, operation="query")
        if top_k <= 0:
            return []
        checked_vector = validate_vector(vector, label="query vector")
        q_filter = translate_index_filter_to_qdrant(merge_org_filter(oid, filter_dict or {}))

        def _query() -> list[dict[str, Any]]:
            client = self._client_instance()
            from local_rag.index.legacy_metadata import repair_qdrant_collection

            ensure_qdrant_payload_indexes(client, name)
            repair_qdrant_collection(client, name)
            response = client.query_points(
                collection_name=name,
                query=checked_vector,
                limit=top_k,
                query_filter=q_filter,
                with_payload=True,
            )
            hits: list[dict[str, Any]] = []
            for point in response.points or []:
                raw_payload = dict(point.payload or {})
                chunk_id = chunk_id_from_qdrant_payload(point.id, raw_payload)
                payload = coerce_metadata_row(raw_payload)
                payload["org_id"] = oid
                doc = str(payload.pop("text", "") or "")
                payload.pop("chunk_id", None)
                hits.append({
                    "id": chunk_id,
                    "document": doc,
                    "score": round(float(point.score or 0.0), 4),
                    "payload": payload,
                })
            return hits

        return run_with_retry("query", _query, collection_name=name, org_id=oid)

    def count(self, collection_name: str, org_id: str) -> int:
        name = (collection_name or "").strip()
        if not name:
            raise ValueError("collection_name is required")
        oid = require_non_empty_org_id(org_id, operation="count")
        q_filter = translate_index_filter_to_qdrant(merge_org_filter(oid, {}))

        def _count() -> int:
            client = self._client_instance()
            result = client.count(collection_name=name, count_filter=q_filter, exact=True)
            return int(getattr(result, "count", 0) or 0)

        return run_with_retry("count", _count, collection_name=name, org_id=oid)

    def iter_batches(
        self,
        collection_name: str,
        org_id: str,
        batch_size: int = 2000,
    ) -> Iterator[tuple[list[str], list[list[float]], list[str], list[dict[str, Any]]]]:
        name = (collection_name or "").strip()
        if not name:
            raise ValueError("collection_name is required")
        oid = require_non_empty_org_id(org_id, operation="iter_batches")
        capped = max(1, int(batch_size))
        q_filter = translate_index_filter_to_qdrant(merge_org_filter(oid, {}))
        client = self._client_instance()
        next_offset = None
        while True:
            points, next_offset = client.scroll(
                collection_name=name,
                scroll_filter=q_filter,
                limit=capped,
                offset=next_offset,
                with_payload=True,
                with_vectors=True,
            )
            if not points:
                break
            ids: list[str] = []
            vectors: list[list[float]] = []
            docs: list[str] = []
            payloads: list[dict[str, Any]] = []
            for point in points:
                raw_payload = dict(point.payload or {})
                payload = coerce_metadata_row(raw_payload)
                payload["org_id"] = oid
                doc = str(payload.pop("text", "") or "")
                ids.append(chunk_id_from_qdrant_payload(point.id, raw_payload))
                payload.pop("chunk_id", None)
                vectors.append(list(point.vector or []))
                docs.append(doc)
                payloads.append(payload)
            yield ids, vectors, docs, payloads
            if next_offset is None:
                break
