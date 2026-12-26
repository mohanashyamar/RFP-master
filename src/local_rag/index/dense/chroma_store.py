"""ChromaDB dense store adapter implementing DenseVectorStore."""

from __future__ import annotations

from typing import Any, Callable

from local_rag.db_crypto import collection_add_batch
from local_rag.index.bm25_store import decode_stored_hit
from local_rag.index.dense.chroma_client_helpers import merge_org_chroma_where, resolve_chroma_org_id
from local_rag.index.engines._helpers import payload_org_id
from local_rag.index.filters import IndexFilter
from local_rag.index.parent_child import search_result_from_stored_hit
from local_rag.index.types import SearchResult, similarity_from_chroma_cosine_distance
from local_rag.index.vector_validation import validate_parallel_lengths, validate_vector_batch
from local_rag.ingest.source_key import source_lookup_keys
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError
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

    def count(self, *, org_id: str | None = None) -> int:
        if self._collection is None:
            return 0
        oid = resolve_chroma_org_id(org_id=org_id, operation="count")
        where = merge_org_chroma_where(oid, None)
        try:
            return int(self._collection.count(where=where))
        except TypeError:
            row = self._collection.get(where=where, include=[])
            return len(row.get("ids") or [])

    def get_chunks_for_source(
        self,
        source: str,
        *,
        org_id: str | None = None,
    ) -> tuple[list[str], list[dict]]:
        oid = resolve_chroma_org_id(org_id=org_id, operation="get_chunks_for_source")
        all_ids: list[str] = []
        all_metas: list[dict] = []
        seen: set[str] = set()
        for lookup in source_lookup_keys(source):
            try:
                from local_rag.index.engines._helpers import merge_org_filter

                where = merge_org_filter(oid, {"source": {"$eq": lookup}})
                row = self._collection.get(
                    where=where,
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
        if not documents and not ids and not metadatas:
            return
        validate_parallel_lengths(ids=ids, documents=documents, metadatas=metadatas)
        batch_org = payload_org_id(metadatas[0])
        for index, meta in enumerate(metadatas):
            if payload_org_id(meta) != batch_org:
                raise OrgIsolationError(
                    f"cross-org upsert blocked in chroma dense store at index {index}"
                )
        batch_size = max(1, int(active_rag_config().ingest.batch_size))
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

    def delete_by_ids(self, ids: list[str], *, org_id: str | None = None) -> None:
        if not ids or self._collection is None:
            return
        oid = resolve_chroma_org_id(org_id=org_id, operation="delete_by_ids")
        row = self._collection.get(ids=ids, include=["metadatas"])
        allowed: list[str] = []
        for chunk_id, meta in zip(row.get("ids") or [], row.get("metadatas") or []):
            meta_org = str((meta or {}).get("org_id") or "").strip()
            if meta_org == oid:
                allowed.append(chunk_id)
        if allowed:
            self._collection.delete(ids=allowed)

    def delete_by_source(self, source: str, *, org_id: str | None = None) -> int:
        oid = resolve_chroma_org_id(org_id=org_id, operation="delete_by_source")
        before = self.count(org_id=oid)
        from local_rag.index.engines._helpers import merge_org_filter

        self._collection.delete(where=merge_org_filter(oid, {"source": {"$eq": source}}))
        return max(0, before - self.count(org_id=oid))

    def query_by_text(
        self,
        query: str,
        top_k: int,
        filters: IndexFilter = None,
        *,
        org_id: str | None = None,
    ) -> list[SearchResult]:
        oid = resolve_chroma_org_id(org_id=org_id, filters=filters, operation="query_by_text")
        if top_k <= 0:
            return []
        from local_rag.index.filters_chroma import (
            matches_contains_post_filters,
            split_chroma_contains_filters,
        )

        raw_where = merge_org_chroma_where(oid, filters)
        where, contains_filters = split_chroma_contains_filters(raw_where)
        raw_embeddings = self._embed_query([query])
        embeddings, _ = validate_vector_batch(raw_embeddings)
        if not embeddings:
            raise ValueError("query embedding must not be empty")
        from local_rag.index.legacy_metadata import repair_chroma_collection

        collection_name = str(getattr(self._collection, "name", "") or "chroma")
        repair_chroma_collection(self._collection, cache_key=f"chroma-store:{collection_name}")
        fetch_k = min(max(top_k * 4, top_k + 20), 200) if contains_filters else top_k
        try:
            coll_count = int(self._collection.count())
        except Exception:
            coll_count = fetch_k
        if coll_count <= 0:
            return []
        effective_k = min(fetch_k, max(1, coll_count))
        kwargs: dict = {
            "query_embeddings": embeddings,
            "n_results": effective_k,
            "include": ["documents", "metadatas", "distances"],
        }
        if where:
            kwargs["where"] = where
        try:
            res = self._collection.query(**kwargs)
        except Exception as exc:
            if "n_results" in str(exc).lower() and effective_k > 1:
                kwargs["n_results"] = 1
                res = self._collection.query(**kwargs)
            else:
                raise
        doc_rows = res.get("documents") or []
        if not doc_rows:
            return []
        docs = doc_rows[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        id_rows = (res.get("ids") or [[]])[0]
        hits: list[SearchResult] = []
        for index, doc in enumerate(docs):
            meta = metas[index] if index < len(metas) else {}
            chunk_id = id_rows[index] if index < len(id_rows) else ""
            doc, meta = decode_stored_hit(doc, meta)
            if contains_filters and not matches_contains_post_filters(meta, contains_filters):
                continue
            dist = dists[index] if index < len(dists) else 1.0
            hits.append(search_result_from_stored_hit(
                doc,
                meta,
                chunk_id=chunk_id or "",
                vector_score=round(similarity_from_chroma_cosine_distance(dist), 4),
            ))
            if len(hits) >= top_k:
                break
        return hits

    def iter_all_chunks(
        self,
        *,
        org_id: str | None = None,
        batch_size: int = 5000,
    ):
        if self._collection is None:
            return
        oid = resolve_chroma_org_id(org_id=org_id, operation="iter_all_chunks")
        where = merge_org_chroma_where(oid, None)
        offset = 0
        capped = max(1, int(batch_size))
        while True:
            row = self._collection.get(
                where=where,
                include=["documents", "metadatas"],
                limit=capped,
                offset=offset,
            )
            ids = row.get("ids") or []
            if not ids:
                break
            docs = row.get("documents") or []
            metas = row.get("metadatas") or []
            yield ids, docs, metas
            offset += len(ids)
            if len(ids) < capped:
                break
