"""Qdrant native hybrid provider (Gap 3 Phase 2 option A)."""

from __future__ import annotations

import os

from local_rag.index.types import SearchResult


class QdrantHybridProvider:
    name = "qdrant-hybrid"

    def __init__(self) -> None:
        self._collection = os.getenv("QDRANT_COLLECTION", "org_kb").strip()

    def is_ready(self) -> bool:
        return bool(os.getenv("QDRANT_URL", "").strip())

    def reload(self) -> None:
        return None

    def search(self, query: str, top_k: int, _filters: dict | None = None) -> list[SearchResult]:
        url = os.getenv("QDRANT_URL", "").strip()
        if not url:
            return []
        try:
            from qdrant_client import QdrantClient
            from qdrant_client.http import models
        except ImportError:
            return []
        client = QdrantClient(url=url)
        dense = client.embeddings.create if hasattr(client, "embeddings") else None
        if dense is None:
            return []
        vector = dense(input=query, model=os.getenv("QDRANT_EMBED_MODEL", "dense"))  # type: ignore[attr-defined]
        response = client.query_points(
            collection_name=self._collection,
            prefetch=[
                models.Prefetch(query=vector, using="dense", limit=top_k),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            limit=top_k,
        )
        results: list[SearchResult] = []
        from local_rag.index.parent_child import search_result_from_stored_hit

        for point in response.points:
            payload = point.payload or {}
            doc = str(payload.get("text", ""))
            meta = {k: v for k, v in payload.items() if k != "text"}
            results.append(search_result_from_stored_hit(
                doc,
                meta,
                chunk_id=str(point.id),
                vector_score=float(point.score or 0.0),
            ))
        return results
