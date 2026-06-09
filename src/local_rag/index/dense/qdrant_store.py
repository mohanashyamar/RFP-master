"""Qdrant dense store adapter."""

from __future__ import annotations

import os
from typing import Any

from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.filters import IndexFilter
from local_rag.index.filters_qdrant import translate_index_filter_to_qdrant
from local_rag.index.parent_child import search_result_from_stored_hit
from local_rag.index.types import SearchResult
from local_rag.ingest.source_key import source_lookup_keys
from local_rag.runtime_config.access import active_rag_config


def _qdrant_url() -> str:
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


def _collection_name() -> str:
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

    @classmethod
    def from_runtime_config(cls) -> QdrantDenseStore:
        cfg = active_rag_config()
        return cls(url=_qdrant_url(), collection=_collection_name(), embedding_model=cfg.models.embedding_model)

    def _client_instance(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from qdrant_client import QdrantClient
        except ImportError as exc:
            raise RuntimeError("qdrant-client package is required for Qdrant backend") from exc
        self._client = QdrantClient(url=self._url)
        return self._client

    def _embedding_provider(self):
        from local_rag.providers.factory import build_embedding_provider

        return build_embedding_provider(self._embedding_model)

    def is_ready(self) -> bool:
        if not self._url:
            return False
        try:
            client = self._client_instance()
            client.get_collection(self._collection)
            return True
        except Exception:
            return False

    def count(self) -> int:
        client = self._client_instance()
        info = client.get_collection(self._collection)
        return int(getattr(info, "points_count", 0) or 0)

    def iter_all_chunks(self, *, batch_size: int = 5000):
        client = self._client_instance()
        next_offset = None
        while True:
            points, next_offset = client.scroll(
                collection_name=self._collection,
                limit=batch_size,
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
                ids.append(str(point.id))
                docs.append(str(payload.get("text", "")))
                metas.append({k: v for k, v in payload.items() if k != "text"})
            yield ids, docs, metas
            if next_offset is None:
                break

    def get_chunks_for_source(self, source: str) -> tuple[list[str], list[dict]]:
        from qdrant_client.http import models

        client = self._client_instance()
        all_ids: list[str] = []
        all_metas: list[dict] = []
        seen: set[str] = set()
        for lookup in source_lookup_keys(source):
            scroll_filter = models.Filter(
                must=[models.FieldCondition(key="source", match=models.MatchValue(value=lookup))]
            )
            points, _ = client.scroll(
                collection_name=self._collection,
                scroll_filter=scroll_filter,
                limit=10_000,
                with_payload=True,
            )
            for point in points:
                point_id = str(point.id)
                if point_id in seen:
                    continue
                seen.add(point_id)
                payload = point.payload or {}
                all_ids.append(point_id)
                all_metas.append({k: v for k, v in payload.items() if k != "text"})
        return all_ids, all_metas

    def upsert_batch(
        self,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict],
    ) -> None:
        if not documents:
            return
        from qdrant_client.http import models

        provider = self._embedding_provider()
        vectors = provider.embed_documents(documents)
        client = self._client_instance()
        points = []
        for chunk_id, doc, meta, vector in zip(ids, documents, metadatas, vectors):
            payload = coerce_metadata_row(meta)
            payload["text"] = doc
            points.append(models.PointStruct(id=chunk_id, vector=vector, payload=payload))
        client.upsert(collection_name=self._collection, points=points)

    def delete_by_ids(self, ids: list[str]) -> None:
        if not ids:
            return
        client = self._client_instance()
        from qdrant_client.http import models

        client.delete(
            collection_name=self._collection,
            points_selector=models.PointIdsList(points=ids),
        )

    def delete_by_source(self, source: str) -> int:
        before = self.count()
        from qdrant_client.http import models

        client = self._client_instance()
        client.delete(
            collection_name=self._collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[models.FieldCondition(key="source", match=models.MatchValue(value=source))]
                )
            ),
        )
        after = self.count()
        return max(0, before - after)

    def query_by_text(
        self,
        query: str,
        top_k: int,
        filters: IndexFilter = None,
    ) -> list[SearchResult]:
        provider = self._embedding_provider()
        vector = provider.embed_query(query)
        q_filter = translate_index_filter_to_qdrant(filters)
        client = self._client_instance()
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
            doc = str(payload.get("text", ""))
            meta = {k: v for k, v in payload.items() if k != "text"}
            hits.append(search_result_from_stored_hit(
                doc,
                meta,
                chunk_id=str(point.id),
                vector_score=float(point.score or 0.0),
            ))
        return hits
