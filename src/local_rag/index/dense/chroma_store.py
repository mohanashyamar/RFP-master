"""ChromaDB dense store adapter implementing DenseVectorStore."""

from __future__ import annotations

from typing import Any, Callable

from local_rag.db_crypto import collection_add_batch
from local_rag.index.bm25_store import decode_stored_hit
from local_rag.index.filters import IndexFilter
from local_rag.index.filters_chroma import translate_index_filter_to_chroma
from local_rag.index.parent_child import search_result_from_stored_hit
from local_rag.index.types import SearchResult, similarity_from_chroma_cosine_distance
from local_rag.ingest.source_key import source_lookup_keys
from local_rag.logger import log
from local_rag.runtime_config.access import active_rag_config


class ChromaDenseStore:
    """Wrap a Chroma collection + embedding functions for kernel dense operations."""

    def __init__(
        self,
        collection: Any,
        *,
        embed_query: Callable[[list[str]], list[list[float]]],
        embed_documents: Callable[[list[str]], list[list[float]]] | None = None,
    ) -> None:
        self._collection = collection
        self._embed_query = embed_query
        self._embed_documents = embed_documents

    def is_ready(self) -> bool:
        return self._collection is not None

    def count(self) -> int:
        if self._collection is None:
            return 0
        return int(self._collection.count())

    def get_chunks_for_source(self, source: str) -> tuple[list[str], list[dict]]:
        all_ids: list[str] = []
        all_metas: list[dict] = []
        seen: set[str] = set()
        for lookup in source_lookup_keys(source):
            try:
                row = self._collection.get(
                    where={"source": {"$eq": lookup}},
                    include=["metadatas"],
                )
            except Exception as exc:
                log.warning("get_chunks_for_source failed for %s: %s", lookup, exc)
                continue
            for chunk_id, meta in zip(row.get("ids") or [], row.get("metadatas") or []):
                if chunk_id and chunk_id not in seen:
                    seen.add(chunk_id)
                    all_ids.append(chunk_id)
                    all_metas.append(meta or {})
        return all_ids, all_metas

    def upsert_batch(
        self,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict],
    ) -> None:
        if not documents:
            return
        batch_size = active_rag_config().ingest.batch_size
        embed_fn = self._embed_documents
        for start in range(0, len(documents), batch_size):
            end = start + batch_size
            if embed_fn is not None:
                collection_add_batch(
                    self._collection,
                    embed_fn,
                    ids[start:end],
                    documents[start:end],
                    metadatas[start:end],
                    batch_size=batch_size,
                )
            else:
                self._collection.add(
                    ids=ids[start:end],
                    documents=documents[start:end],
                    metadatas=metadatas[start:end],
                )

    def delete_by_ids(self, ids: list[str]) -> None:
        if ids:
            self._collection.delete(ids=ids)

    def delete_by_source(self, source: str) -> int:
        before = self.count()
        self._collection.delete(where={"source": {"$eq": source}})
        return max(0, before - self.count())

    def query_by_text(
        self,
        query: str,
        top_k: int,
        filters: IndexFilter = None,
    ) -> list[SearchResult]:
        where = translate_index_filter_to_chroma(filters)
        embeddings = self._embed_query([query])
        kwargs: dict = {
            "query_embeddings": embeddings,
            "n_results": top_k,
            "include": ["documents", "metadatas", "distances"],
        }
        if where:
            kwargs["where"] = where
        res = self._collection.query(**kwargs)
        docs = res["documents"][0]
        metas = res["metadatas"][0]
        dists = res["distances"][0]
        id_rows = (res.get("ids") or [[]])[0]
        hits: list[SearchResult] = []
        for index, doc in enumerate(docs):
            meta = metas[index]
            chunk_id = id_rows[index] if index < len(id_rows) else ""
            doc, meta = decode_stored_hit(doc, meta)
            hits.append(search_result_from_stored_hit(
                doc,
                meta,
                chunk_id=chunk_id or "",
                vector_score=round(similarity_from_chroma_cosine_distance(dists[index]), 4),
            ))
        return hits
