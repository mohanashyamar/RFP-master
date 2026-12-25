"""Chroma HTTP VectorEngine driver."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.engines._helpers import (
    chunk_id_from_payload,
    merge_org_filter,
    payload_org_id,
    require_non_empty_org_id,
    run_with_retry,
)
from local_rag.index.filters_chroma import translate_index_filter_to_chroma
from local_rag.index.vector_engine import VectorEngine
from local_rag.index.vector_validation import validate_vector, validate_vector_batch
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError
from local_rag.org.storage import org_database, org_tenant
from local_rag.vectorstore.chroma_client import create_chroma_client, provision_org_chroma


class ChromaEngine(VectorEngine):
    """Chroma HTTP adapter with org tenant provisioning and metadata isolation."""

    def __init__(self, *, org_id: str | None = None) -> None:
        self._bound_org_id = (org_id or "").strip() or None
        self._client: Any = None
        self._tenant: str | None = None
        self._database: str | None = None
        self._expected_dimension: int | None = None

    def _resolve_org(self, org_id: str) -> str:
        return require_non_empty_org_id(org_id, operation="chroma")

    def _client_for_org(self, org_id: str) -> Any:
        oid = self._resolve_org(org_id)
        tenant = org_tenant(oid)
        database = org_database(oid)
        if self._client is not None and self._tenant == tenant and self._database == database:
            return self._client
        provision_org_chroma(oid, database_name=database)
        self._client = create_chroma_client(tenant=tenant, database=database)
        self._tenant = tenant
        self._database = database
        return self._client

    def is_ready(self) -> bool:
        from local_rag.vectorstore.chroma_client import chroma_http_enabled

        if not chroma_http_enabled():
            return False
        try:
            from local_rag.runtime.chroma_status import chroma_deployment_info

            info = chroma_deployment_info()
            return bool(info.get("reachable"))
        except Exception as exc:
            log.warning("[chroma_engine] readiness check failed error=%s", exc)
            return False

    def create_collection(self, collection_name: str, dimension: int) -> bool:
        name = (collection_name or "").strip()
        if not name:
            raise ValueError("collection_name is required")
        if dimension <= 0:
            raise ValueError("dimension must be positive")
        oid = self._bound_org_id
        if not oid:
            raise OrgIsolationError("org_id must be bound on ChromaEngine for create_collection")

        def _create() -> bool:
            client = self._client_for_org(oid)
            metadata = {"hnsw:space": "cosine", "dimension": str(dimension)}
            client.get_or_create_collection(name=name, metadata=metadata)
            self._expected_dimension = dimension
            log.info("[chroma_engine] collection ready collection=%s org_id=%s", name, oid)
            return True

        return run_with_retry("create_collection", _create, collection_name=name, org_id=oid)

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
            row_org = payload_org_id(payload)
            if row_org != oid:
                raise OrgIsolationError(
                    f"cross-org upsert blocked at payload index {index}"
                )
        cleaned_vectors, dim = validate_vector_batch(vectors, expected_dim=self._expected_dimension)
        if self._expected_dimension is None and dim > 0:
            self._expected_dimension = dim

        def _upsert() -> int:
            client = self._client_for_org(oid)
            collection = client.get_or_create_collection(name=name)
            ids = [chunk_id_from_payload(dict(p), index=i) for i, p in enumerate(payloads)]
            metas = [coerce_metadata_row(dict(p)) for p in payloads]
            collection.upsert(
                ids=ids,
                embeddings=cleaned_vectors,
                documents=documents,
                metadatas=metas,
            )
            log.info("[chroma_engine] upsert complete collection=%s org_id=%s rows=%d", name, oid, count)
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
        from local_rag.index.filters_chroma import (
            matches_contains_post_filters,
            split_chroma_contains_filters,
        )

        raw_where = translate_index_filter_to_chroma(merge_org_filter(oid, filter_dict or {}))
        where, contains_filters = split_chroma_contains_filters(raw_where)

        def _query() -> list[dict[str, Any]]:
            client = self._client_for_org(oid)
            collection = client.get_or_create_collection(name=name)
            from local_rag.index.legacy_metadata import repair_chroma_collection

            repair_chroma_collection(collection, cache_key=f"chroma:{oid}:{name}")
            fetch_k = min(max(top_k * 4, top_k + 20), 200) if contains_filters else top_k
            try:
                coll_count = int(collection.count())
            except Exception:
                coll_count = fetch_k
            if coll_count <= 0:
                return []
            effective_k = min(fetch_k, max(1, coll_count))
            kwargs: dict[str, Any] = {
                "query_embeddings": [checked_vector],
                "n_results": effective_k,
                "include": ["documents", "metadatas", "distances"],
            }
            if where:
                kwargs["where"] = where
            result = collection.query(**kwargs)
            hits: list[dict[str, Any]] = []
            ids = (result.get("ids") or [[]])[0]
            docs = (result.get("documents") or [[]])[0]
            metas = (result.get("metadatas") or [[]])[0]
            distances = (result.get("distances") or [[]])[0]
            for chunk_id, doc, meta, distance in zip(ids, docs, metas, distances):
                payload = coerce_metadata_row(meta or {})
                if contains_filters and not matches_contains_post_filters(payload, contains_filters):
                    continue
                payload["org_id"] = oid
                payload["chunk_id"] = str(chunk_id)
                score = max(0.0, min(1.0, 1.0 - float(distance or 0.0)))
                hits.append({
                    "id": str(chunk_id),
                    "document": str(doc or ""),
                    "score": round(score, 4),
                    "payload": payload,
                })
                if len(hits) >= top_k:
                    break
            return hits

        return run_with_retry("query", _query, collection_name=name, org_id=oid)

    def count(self, collection_name: str, org_id: str) -> int:
        name = (collection_name or "").strip()
        if not name:
            raise ValueError("collection_name is required")
        oid = require_non_empty_org_id(org_id, operation="count")
        where = translate_index_filter_to_chroma(merge_org_filter(oid, {}))

        def _count() -> int:
            client = self._client_for_org(oid)
            collection = client.get_or_create_collection(name=name)
            if not where:
                return int(collection.count())
            try:
                return int(collection.count(where=where))
            except TypeError:
                batch = collection.get(where=where, include=[])
                return len(batch.get("ids") or [])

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
        where = translate_index_filter_to_chroma(merge_org_filter(oid, {}))
        offset = 0
        client = self._client_for_org(oid)
        collection = client.get_or_create_collection(name=name)
        while True:
            batch = collection.get(
                where=where,
                limit=capped,
                offset=offset,
                include=["embeddings", "documents", "metadatas"],
            )
            ids = batch.get("ids") or []
            if not ids:
                break
            docs = batch.get("documents") or []
            metas = batch.get("metadatas") or []
            vectors = batch.get("embeddings") or []
            payloads: list[dict[str, Any]] = []
            for meta in metas:
                row = coerce_metadata_row(meta or {})
                row["org_id"] = oid
                payloads.append(row)
            yield list(ids), list(vectors), list(docs), payloads
            if len(ids) < capped:
                break
            offset += len(ids)
