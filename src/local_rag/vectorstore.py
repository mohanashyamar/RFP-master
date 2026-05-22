"""
core/vectorstore.py
-------------------
Shared vector database operations used by BOTH the MCP server
and the FastAPI REST layer.

Centralised here so there is exactly ONE place to change if
we swap ChromaDB for Qdrant, Pinecone, Weaviate, etc. later.

The embedding model and collection settings are read from core/config.py.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict

import chromadb

from local_rag.logger import log

from local_rag import config
from local_rag.inference.hf_offline import hf_model_kwargs, is_hf_offline, offline_load_error_hint
from local_rag.index.bm25_store import (
    decode_stored_hit as _decode_stored_hit,
    load_bm25_payload,
    search_bm25_payload,
)
from local_rag.index.embedding_functions import (
    ChromaEmbeddingFunction,
    Qwen3EmbeddingFunction,
    get_selected_embedding_model,
    get_selected_embedding_provider,
    resolve_local_embedding_family as _resolve_local_embedding_family,
)

_get_selected_embedding_provider = get_selected_embedding_provider
_get_selected_embedding_model = get_selected_embedding_model

from local_rag.index.types import (
    DEFAULT_TOP_N,
    KBStatus,
    SearchDiagnostics,
    SearchResult,
    similarity_from_chroma_cosine_distance,
)
from local_rag.index.fusion import (
    align_sparse_chunk_ids_from_dense as _align_sparse_chunk_ids_from_dense,
    result_fusion_key as _result_fusion_key,
    weighted_reciprocal_rank_fusion as _weighted_reciprocal_rank_fusion,
)
from local_rag.index.parent_child import search_result_from_stored_hit

# Written whenever ingest/clean mutates Chroma or BM25 on disk. Other processes
# (e.g. Claude Desktop MCP) compare this to their last-seen value and call load()
# so in-memory Collection handles never point at deleted Chroma UUIDs.
KB_REVISION_MARKER = ".kb_epoch"
_last_synced_kb_revision: str = ""
_store_lock = threading.RLock()


def read_kb_revision_marker() -> str:
    path = config.active_vector_db_path() / KB_REVISION_MARKER
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def bump_kb_revision_marker() -> None:
    """Notify all processes that the on-disk KB changed (must call after Chroma/BM25 writes)."""
    path = config.active_vector_db_path() / KB_REVISION_MARKER
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(time.time_ns()), encoding="utf-8")


def _mark_kb_revision_synced() -> None:
    global _last_synced_kb_revision
    _last_synced_kb_revision = read_kb_revision_marker()


class VectorStoreManager:
    """Singleton manager for the hybrid search pipeline (ChromaDB dense + BM25 sparse)."""
    
    def __init__(self) -> None:
        self._lock = _store_lock
        self._collection = None
        self._models_loaded = False
        self._bm25_payload = None
        self._embed_fn_doc   = None   # used at ingest time (no prompt)
        self._embed_fn_query = None   # used at query time (with retrieval instruction)
        self._source_files: list[str] = []   # cached at load time to avoid O(n) status() calls
        self._selected_embedding_model = config.EMBEDDING_MODEL
        self._dimension_mismatch_message = ""
        self._bound_fingerprint: tuple[str, str, str] | None = None

    def is_ready(self) -> bool:
        with self._lock:
            return self._models_loaded and self._collection is not None

    def _binding_fingerprint(self) -> tuple[str, str, str]:
        return (
            str(config.active_vector_db_path()),
            config.active_collection_name(),
            get_selected_embedding_model(),
        )

    def load(self, *, force: bool = False) -> bool:
        with self._lock:
            if not force and self._can_refresh_in_place():
                return self._refresh_sidecars_unlocked()
            self._models_loaded = False
            self._bound_fingerprint = None
            return self._load_unlocked()

    def _can_refresh_in_place(self) -> bool:
        return (
            self._models_loaded
            and self._collection is not None
            and self._bound_fingerprint == self._binding_fingerprint()
        )

    def _refresh_sidecars_unlocked(self) -> bool:
        """Reload BM25 + source list when Chroma binding unchanged (no embedding reload)."""
        self._bm25_payload = load_bm25_payload(config.active_vector_db_path())
        try:
            all_meta = self._collection.get(include=["metadatas"])
            self._source_files = sorted({
                m.get("source", "Unknown")
                for m in (all_meta.get("metadatas") or [])
                if m.get("source")
            })
        except Exception:
            self._source_files = []
        _mark_kb_revision_synced()
        return True

    def _load_unlocked(self) -> bool:
        t0 = time.perf_counter()
        selected_model = get_selected_embedding_model()
        self._selected_embedding_model = selected_model
        self._dimension_mismatch_message = ""
        log.info(f"[vectorstore] Loading embedding model: {selected_model}")

        try:
            from sentence_transformers import SentenceTransformer
            from local_rag.embeddings.registry import effective_embedding_model
            load_ref = effective_embedding_model(config.EMBEDDING_MODEL)
            shared_st_model = SentenceTransformer(
                load_ref, trust_remote_code=True, **hf_model_kwargs(),
            )
            fam = _resolve_local_embedding_family(config.EMBEDDING_MODEL)
            log.info(f"[vectorstore] Local embedding model loaded (family={fam}).")

            self._embed_fn_doc   = ChromaEmbeddingFunction(
                config.EMBEDDING_MODEL,
                is_query=False,
                shared_model=shared_st_model,
            )
            self._embed_fn_query = ChromaEmbeddingFunction(
                config.EMBEDDING_MODEL,
                is_query=True,
                shared_model=shared_st_model,
            )

            client = chromadb.PersistentClient(path=str(config.active_vector_db_path()))

            # Try to get existing collection, create empty one if it doesn't exist
            try:
                self._collection = client.get_collection(
                    name=config.active_collection_name(),
                    embedding_function=self._embed_fn_doc,
                )
                log.info(f"[vectorstore] Found existing collection with {self._collection.count()} chunks")
            except (chromadb.errors.NotFoundError, ValueError):
                # Collection doesn't exist, create an empty one
                log.info(f"[vectorstore] Creating new empty collection '{config.active_collection_name()}'")
                self._collection = client.create_collection(
                    name=config.active_collection_name(),
                    embedding_function=self._embed_fn_doc,
                )
            count = self._collection.count()
            if count > 0:
                probe_row = self._collection.get(limit=1, include=["embeddings"])
                stored_embeddings = probe_row.get("embeddings")
                if stored_embeddings is None:
                    stored_embeddings = []
                if len(stored_embeddings) > 0 and len(stored_embeddings[0]) > 0:
                    stored_dimension = len(stored_embeddings[0])
                    active_dimension = self._embed_fn_query.get_embedding_dimension()
                    if stored_dimension != active_dimension:
                        self._dimension_mismatch_message = (
                            "Embedding dimension mismatch detected. "
                            f"Collection '{config.active_collection_name()}' expects dimension {stored_dimension}, "
                            f"but active embedding model '{selected_model}' produces dimension {active_dimension}. "
                            "Rebuild/re-ingest the vector collection after switching embedding model/provider."
                        )
                        log.error(f"[vectorstore] {self._dimension_mismatch_message}")
                        self._models_loaded = False
                        return False
            try:
                coll_meta = dict(self._collection.metadata or {})
            except Exception:
                coll_meta = {}
            space = coll_meta.get("hnsw:space")
            has_space = space is not None and str(space).strip() != ""
            if has_space and str(space) != "cosine":
                log.warning(
                    f"[vectorstore] Collection hnsw:space is '{space}', not cosine — "
                    "similarity_from_chroma_cosine_distance may not match retrieval metric."
                )
            elif not has_space:
                log.warning(
                    "[vectorstore] Collection metadata has no hnsw:space — "
                    "assuming cosine for dense similarity conversion."
                )
            
            self._bm25_payload = load_bm25_payload(config.active_vector_db_path())
            if self._bm25_payload:
                log.info("[vectorstore] Loaded BM25 sparse index.")
            else:
                log.info("[vectorstore] BM25 index not found. Will work without sparse search.")
                
            # Cache source file list at load time so status() doesn't need to
            # pull every metadata record on each call.
            try:
                all_meta = self._collection.get(include=["metadatas"])
                self._source_files = sorted({m.get("source", "Unknown") for m in all_meta["metadatas"]})
            except Exception:
                self._source_files = []

            self._models_loaded = True
            self._bound_fingerprint = self._binding_fingerprint()
            elapsed = time.perf_counter() - t0
            chunk_count = self._collection.count() if self._collection else 0
            log.info(f"[vectorstore] Ready in {elapsed:.1f}s — {chunk_count} chunks")
            _mark_kb_revision_synced()
            return True
        except Exception as e:
            if is_hf_offline():
                log.error(f"[vectorstore] {offline_load_error_hint(selected_model)}")
            log.error(f"[vectorstore] Unexpected load error: {e}")
            return False

    def status(self) -> KBStatus:
        if not self.is_ready():
            return KBStatus(
                ready=False, chunk_count=0, source_files=[],
                embedding_model=self._selected_embedding_model,
                db_path=str(config.active_vector_db_path()),
                message=self._dimension_mismatch_message or "Knowledge base not loaded. Upload documents via the UI and run ingest.",
            )
        count = self._collection.count()
        return KBStatus(
            ready=True,
            chunk_count=count,
            source_files=self._source_files,
            embedding_model=self._selected_embedding_model,
            db_path=str(config.active_vector_db_path()),
        )

    def search_collection(self, query_texts: list[str], n_results: int,
                          where: dict | None = None) -> dict:
        """Isolated db query wrapper for cleaner exception handling."""
        with self._lock:
            return self._search_collection_unlocked(query_texts, n_results, where)

    def _search_collection_unlocked(self, query_texts: list[str], n_results: int,
                                    where: dict | None = None) -> dict:
        query_embeddings = self._embed_fn_query(query_texts)
        kwargs = dict(
            query_embeddings=query_embeddings,
            n_results=n_results,
            # NOTE:
            # Some Chroma versions reject "ids" in query(include=...).
            # IDs are optional for our retrieval flow because dedupe can fallback
            # to content-hash keys when IDs are unavailable.
            include=["documents", "metadatas", "distances"],
        )
        if where:
            kwargs["where"] = where
        try:
            return self._collection.query(**kwargs)
        except (chromadb.errors.NotFoundError, ValueError) as err:
            log.warning(
                f"[vectorstore] Chroma query failed (collection recreated or stale handle?): {err} "
                "— reloading from disk once."
            )
            if self.load():
                query_embeddings = self._embed_fn_query(query_texts)
                kwargs["query_embeddings"] = query_embeddings
                return self._collection.query(**kwargs)
            raise
        
    def search_bm25(self, query: str, n_results: int) -> list[SearchResult]:
        with self._lock:
            return search_bm25_payload(self._bm25_payload, query, n_results)

    def count(self) -> int:
        with self._lock:
            if self._collection is None:
                return 0
            return self._collection.count()

    def delete_by_source(self, source: str) -> int:
        """Delete all chunks whose metadata source matches ``source``."""
        with self._lock:
            if self._collection is None:
                return 0
            before = self._collection.count()
            self._collection.delete(where={"source": {"$eq": source}})
            after = self._collection.count()
            return max(0, before - after)

    def reset_binding(self) -> None:
        """Drop in-memory Chroma/BM25 handles without deleting on-disk data."""
        with self._lock:
            self._collection = None
            self._bm25_payload = None
            self._source_files = []
            self._models_loaded = False
            self._bound_fingerprint = None
            self._embed_fn_doc = None
            self._embed_fn_query = None

    def rebuild_bm25_sidecar(self) -> None:
        """Rebuild BM25 index and refresh cached source list from the active collection."""
        with self._lock:
            if self._collection is None:
                return
            from local_rag.index.bm25_store import rebuild_bm25_from_collection
            rebuild_bm25_from_collection(
                self._collection,
                db_path=config.active_vector_db_path(),
            )
            try:
                all_meta = self._collection.get(include=["metadatas"])
                self._source_files = sorted({
                    m.get("source", "Unknown")
                    for m in (all_meta.get("metadatas") or [])
                    if m.get("source")
                })
            except Exception:
                self._source_files = []
            _mark_kb_revision_synced()

    def refresh_sidecars(self) -> bool:
        """Reload BM25 payload and source list when collection binding is unchanged."""
        with self._lock:
            if self._can_refresh_in_place():
                return self._refresh_sidecars_unlocked()
            return False


_MANAGER_CACHE_MAX = 3
_manager_cache: OrderedDict[str, VectorStoreManager] = OrderedDict()
_manager_cache_lock = threading.RLock()


class _DeprecatedDbProxy:
    """Legacy ``vectorstore.db`` access — prefer ``get_db()`` or ``index.operations``."""

    def __getattr__(self, name: str):
        import warnings
        warnings.warn(
            "Accessing vectorstore.db is deprecated. Use get_db(), RAGApp.context, or "
            "local_rag.index.operations instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return getattr(get_db(), name)


# Module-level proxy (legacy); prefer get_db() for per-snapshot isolation.
db = _DeprecatedDbProxy()


def _snapshot_cache_key() -> str:
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    snap = RuntimeSnapshot.current()
    return "|".join([
        snap.get("VECTOR_DB_PATH", ""),
        snap.get("COLLECTION_NAME", ""),
        snap.get("EMBEDDING_MODEL", ""),
    ])


def get_db() -> VectorStoreManager:
    """Return a VectorStoreManager bound to the current runtime snapshot."""
    key = _snapshot_cache_key()
    # Fast path: GIL makes dict reads safe; skip lock on a hit.
    cached = _manager_cache.get(key)
    if cached is not None:
        return cached
    with _manager_cache_lock:
        cached = _manager_cache.get(key)
        if cached is not None:
            return cached
        while len(_manager_cache) >= _MANAGER_CACHE_MAX:
            _, evicted = _manager_cache.popitem(last=False)
            evicted.reset_binding()
        manager = VectorStoreManager()
        _manager_cache[key] = manager
        return manager


def sync_vectorstore_if_kb_rebuilt_externally() -> bool:
    """
    If another process (ingest subprocess, API clean) updated Chroma/BM25 on disk,
    re-run load() so this process drops stale Collection object references.

    Safe to call often; returns immediately when the revision marker is unchanged.
    """
    global _last_synced_kb_revision
    current = read_kb_revision_marker()
    if current == _last_synced_kb_revision:
        return True
    log.info(
        f"[vectorstore] KB disk revision changed ({_last_synced_kb_revision!r} -> {current!r}); "
        "rebinding Chroma + BM25."
    )
    return get_db().load()


def peek_kb_disk_summary() -> KBStatus:
    """
    Read persisted Chroma chunk count from disk without loading SentenceTransformer.

    Used while `db.load()` is still running so callers (e.g. MCP status) can report
    inventory immediately. Semantic search still requires the embedding model.
    """
    try:
        client = chromadb.PersistentClient(path=str(config.active_vector_db_path()))
        coll = client.get_collection(name=config.active_collection_name())
        count = int(coll.count())
        bm25_path = config.active_vector_db_path() / "bm25_index.pkl"
        hint = (
            "Embedding/rerank models still loading — semantic search will work once startup completes. "
            "Chunk count below is read directly from the vector store on disk."
        )
        if not bm25_path.exists():
            hint += " No bm25_index.pkl yet — run ingest for BM25 hybrid retrieval."
        return KBStatus(
            ready=False,
            chunk_count=count,
            source_files=[],
            embedding_model=config.EMBEDDING_MODEL,
            db_path=str(config.active_vector_db_path()),
            message=hint,
        )
    except Exception as err:
        return KBStatus(
            ready=False,
            chunk_count=0,
            source_files=[],
            embedding_model=config.EMBEDDING_MODEL,
            db_path=str(config.active_vector_db_path()),
            message=f"Disk peek failed ({err}). Collection may not exist until first ingest.",
        )


# Proxy functions — use get_db() for snapshot-aware binding
def is_ready() -> bool:
    return get_db().is_ready()

def load() -> bool:
    return get_db().load()

def status() -> KBStatus:
    return get_db().status()


def expand_query_for_search(
    query: str,
    extra: list[str] | None = None,
    mode: str | None = None,
):
    """
    Resolve query expansion for retrieval (local heuristics when mode=smart).

    Returns QueryExpansionResult from local_rag.query_expansion.
    """
    from local_rag.query_expansion import QueryExpansionResult, expand_query, legacy_full_variants

    variant_mode = (mode or config.QUERY_VARIANT_MODE).strip().lower()
    if variant_mode == "minimal":
        original = " ".join(query.split()).strip()
        variants = [original] if original else []
        if extra:
            variants.extend(extra)
        seen: set[str] = set()
        out: list[str] = []
        for v in variants:
            key = v.casefold()
            if v and key not in seen:
                seen.add(key)
                out.append(v)
        return QueryExpansionResult(
            original=original,
            rerank_query=original,
            search_variants=out or [original],
        )
    if variant_mode == "hyde":
        from local_rag.query_expansion import QueryExpansionResult, expand_query
        try:
            from local_rag.llm import generate_hyde_passage
            hypo = generate_hyde_passage(query).strip()
        except Exception as exc:
            log.warning("[vectorstore] HyDE expansion failed, using smart: %s", exc)
            return expand_query_for_search(query, extra, "smart")
        base = expand_query(query)
        variants = list(base.search_variants)
        if hypo:
            variants.insert(1, hypo)
        if extra:
            variants.extend(extra)
        seen, out = set(), []
        for v in variants:
            key = v.casefold()
            if v and key not in seen:
                seen.add(key)
                out.append(v)
        return QueryExpansionResult(
            original=base.original,
            rerank_query=base.rerank_query,
            search_variants=out[: config.QUERY_VARIANT_MAX],
        )
    if variant_mode == "full":
        variants = legacy_full_variants(query)
        if extra:
            variants.extend(extra)
        seen, out = set(), []
        for v in variants:
            key = v.casefold()
            if v and key not in seen:
                seen.add(key)
                out.append(v)
        original = " ".join(query.split()).strip()
        return QueryExpansionResult(
            original=original,
            rerank_query=original,
            search_variants=out or [original],
        )
    expansion = expand_query(query)
    if extra:
        merged = list(expansion.search_variants) + list(extra)
        seen, out = set(), []
        for v in merged:
            key = v.casefold()
            if v and key not in seen:
                seen.add(key)
                out.append(v)
        return QueryExpansionResult(
            original=expansion.original,
            rerank_query=expansion.rerank_query,
            search_variants=out[: config.QUERY_VARIANT_MAX],
        )
    return expansion


def make_query_variants(
    query: str,
    extra: list[str] | None = None,
    mode: str | None = None,
) -> list[str]:
    """
    Generate search query variants for higher recall.

    ``QUERY_VARIANT_MODE``: ``minimal`` | ``smart`` (local heuristics) | ``full`` (legacy).
    """
    return expand_query_for_search(query, extra, mode).search_variants


def search_with_diagnostics(
    queries: list[str], top_n: int = DEFAULT_TOP_N,
    where: dict | None = None,
) -> tuple[list[SearchResult], SearchDiagnostics]:
    """
    Multi-query vector search with deduplication.

    Runs each query variant against the collection, merges and deduplicates
    results, and returns a candidate pool sized for the re-ranker.

    Args:
        queries: One or more query strings (use make_query_variants()).
        top_n:   Desired final result count (after re-ranking).
                 The pool returned is top_n * RERANK_POOL_MULTIPLIER from config.
        where:   Optional ChromaDB metadata filter, e.g.
                 {"source": {"$eq": "rfp.pdf"}} or {"type": {"$eq": "pdf"}}.

    Returns:
        Deduplicated list of SearchResult objects, sorted by vector score.

    Raises:
        RuntimeError: If called before load() has been called successfully.
    """
    if not is_ready():
        raise RuntimeError("Vector store not loaded. Call vectorstore.load() first.")
    sync_vectorstore_if_kb_rebuilt_externally()
    if not is_ready():
        raise RuntimeError("Vector store not loaded after KB sync. Call vectorstore.load() first.")

    store = get_db()
    fetch_n = min(config.VECTOR_FETCH_PER_QUERY, store.count())
    pool_cap = top_n * config.RERANK_POOL_MULTIPLIER
    seen: set[str] = set()
    results: list[SearchResult] = []
    variant_failures = 0

    for q in queries:
        try:
            # 1. Dense Search (Semantic)
            res = store.search_collection(query_texts=[q], n_results=fetch_n, where=where)
            docs = res["documents"][0]
            metas = res["metadatas"][0]
            dists = res["distances"][0]
            id_rows = (res.get("ids") or [[]])[0]
            dense_hits = []
            for i, doc in enumerate(docs):
                meta = metas[i]
                dist = dists[i]
                cid = id_rows[i] if i < len(id_rows) else ""
                doc, meta = _decode_stored_hit(doc, meta)
                dense_hits.append(search_result_from_stored_hit(
                    doc,
                    meta,
                    chunk_id=cid or "",
                    vector_score=round(similarity_from_chroma_cosine_distance(dist), 4),
                ))
                
            # 2. Sparse Search (Keyword)
            sparse_hits = store.search_bm25(query=q, n_results=fetch_n)
            if not store._bm25_payload or not store._bm25_payload.get("ids"):
                _align_sparse_chunk_ids_from_dense(dense_hits, sparse_hits)

            # 3. Hybrid Merge (weighted Reciprocal Rank Fusion)
            fused_hits = _weighted_reciprocal_rank_fusion(
                dense_hits,
                sparse_hits,
                k=config.RRF_K,
                weight_dense=config.RRF_WEIGHT_DENSE,
                weight_sparse=config.RRF_WEIGHT_SPARSE,
            )
            
            # Deduplicate across query variants
            for hit in fused_hits:
                key = _result_fusion_key(hit)
                if key not in seen:
                    seen.add(key)
                    results.append(hit)
                    
        except RuntimeError as re:
            log.error(f"[vectorstore] Engine execution error on query '{q}': {re}")
            variant_failures += 1
            continue
        except Exception as e:
            log.warning(f"[vectorstore] Query variant failed '{q}': {e}")
            variant_failures += 1
            continue

    results.sort(key=lambda r: r.vector_score, reverse=True)
    bounded = results[:pool_cap]
    return bounded, SearchDiagnostics(
        variant_count=len(queries),
        variant_failures=variant_failures,
        candidate_count=len(bounded),
    )


def search(queries: list[str], top_n: int = DEFAULT_TOP_N,
           where: dict | None = None) -> list[SearchResult]:
    results, _ = search_with_diagnostics(queries, top_n=top_n, where=where)
    return results


def hybrid_search(
    query: str,
    *,
    top_n: int = DEFAULT_TOP_N,
    where: dict | None = None,
) -> tuple[list[SearchResult], SearchDiagnostics]:
    """IndexBackend-compatible entry: single-query hybrid retrieval pool."""
    return search_with_diagnostics([query], top_n=top_n, where=where)


