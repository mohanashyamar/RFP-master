"""Chroma dense vector retrieval provider."""

from __future__ import annotations

from local_rag.index.bm25_store import decode_stored_hit
from local_rag.index.filters_chroma import translate_index_filter_to_chroma
from local_rag.index.parent_child import search_result_from_stored_hit
from local_rag.index.types import SearchResult, similarity_from_chroma_cosine_distance


class ChromaDenseProvider:
    """Dense semantic search via Chroma collection query."""

    name = "chroma-dense"

    def __init__(self, store) -> None:
        self._store = store

    def is_ready(self) -> bool:
        return self._store.is_ready()

    def reload(self) -> None:
        return None

    def search(
        self,
        query: str,
        top_k: int,
        filters: dict | None = None,
    ) -> list[SearchResult]:
        where = translate_index_filter_to_chroma(filters)
        res = self._store.search_collection(
            query_texts=[query],
            n_results=top_k,
            where=where,
        )
        docs = res["documents"][0]
        metas = res["metadatas"][0]
        dists = res["distances"][0]
        id_rows = (res.get("ids") or [[]])[0]
        hits: list[SearchResult] = []
        for index, doc in enumerate(docs):
            meta = metas[index]
            dist = dists[index]
            chunk_id = id_rows[index] if index < len(id_rows) else ""
            doc, meta = decode_stored_hit(doc, meta)
            hits.append(search_result_from_stored_hit(
                doc,
                meta,
                chunk_id=chunk_id or "",
                vector_score=round(similarity_from_chroma_cosine_distance(dist), 4),
            ))
        return hits
