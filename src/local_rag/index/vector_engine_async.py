"""Async wrapper around sync VectorEngine implementations."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from local_rag.index.vector_engine import VectorEngine, get_vector_engine


class AsyncVectorEngine:
    """Non-blocking facade for migration and admin routes."""

    def __init__(self, engine: VectorEngine) -> None:
        self._engine = engine

    async def create_collection(self, collection_name: str, dimension: int) -> bool:
        return await asyncio.to_thread(self._engine.create_collection, collection_name, dimension)

    async def upsert(
        self,
        collection_name: str,
        vectors: list[list[float]],
        documents: list[str],
        payloads: list[dict[str, Any]],
    ) -> int:
        return await asyncio.to_thread(
            self._engine.upsert,
            collection_name,
            vectors,
            documents,
            payloads,
        )

    async def query(
        self,
        collection_name: str,
        vector: list[float],
        top_k: int,
        org_id: str,
        filter_dict: dict[str, Any],
    ) -> list[dict[str, Any]]:
        return await asyncio.to_thread(
            self._engine.query,
            collection_name,
            vector,
            top_k,
            org_id,
            filter_dict,
        )

    async def count(self, collection_name: str, org_id: str) -> int:
        return await asyncio.to_thread(self._engine.count, collection_name, org_id)

    async def is_ready(self) -> bool:
        return await asyncio.to_thread(self._engine.is_ready)

    async def iter_batches(
        self,
        collection_name: str,
        org_id: str,
        batch_size: int = 2000,
    ) -> AsyncIterator[tuple[list[str], list[list[float]], list[str], list[dict[str, Any]]]]:
        iterator = self._engine.iter_batches(collection_name, org_id, batch_size)

        def _next_batch() -> tuple[list[str], list[list[float]], list[str], list[dict[str, Any]]] | None:
            try:
                return next(iterator)
            except StopIteration:
                return None

        while True:
            batch = await asyncio.to_thread(_next_batch)
            if batch is None:
                break
            yield batch


def get_async_vector_engine(backend: str | None = None, *, org_id: str | None = None) -> AsyncVectorEngine:
    return AsyncVectorEngine(get_vector_engine(backend, org_id=org_id))
