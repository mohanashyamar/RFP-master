"""ChromaDB + BM25 binding lifecycle for a single runtime snapshot."""

from __future__ import annotations

import threading
import time

import chromadb

from local_rag import config
from local_rag.inference.hf_offline import hf_model_kwargs, is_hf_offline, offline_load_error_hint
from local_rag.index.bm25_store import load_bm25_payload, search_bm25_payload
from local_rag.index.embedding_functions import (
    get_selected_embedding_model,
    resolve_local_embedding_family as _resolve_local_embedding_family,
)
from local_rag.index.types import KBStatus, SearchResult
from local_rag.logger import log
from local_rag.vectorstore.chroma_load import (
    list_source_files,
    load_embedding_functions,
    load_provider_embedding_functions,
    open_or_create_collection,
    validate_stored_dimensions,
    warn_hnsw_space,
)
from local_rag.vectorstore.revision import mark_kb_revision_synced

class VectorStoreManager:
    """Manager for hybrid search (ChromaDB dense + BM25 sparse) for one snapshot binding."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._collection = None
        self._models_loaded = False
        self._bm25_payload = None
        self._embed_fn_doc = None
        self._embed_fn_query = None
        self._source_files: list[str] = []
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
            from local_rag.vectorstore.revision import (
                last_synced_kb_revision,
                read_kb_revision_marker,
            )

            disk_revision = read_kb_revision_marker()
            if not force and disk_revision and disk_revision != last_synced_kb_revision():
                force = True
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
        from local_rag.index.bm25_store_backend import resolve_bm25_store

        self._bm25_payload = resolve_bm25_store().load_payload(config.active_vector_db_path())
        if self._bm25_payload is None:
            self._bm25_payload = load_bm25_payload(config.active_vector_db_path())
        self._source_files = list_source_files(self._collection)
        mark_kb_revision_synced()
        return True

    def _load_unlocked(self) -> bool:
        t0 = time.perf_counter()
        selected_model = get_selected_embedding_model()
        self._selected_embedding_model = selected_model
        self._dimension_mismatch_message = ""
        from local_rag.index.bm25_store_backend import resolve_bm25_store
        from local_rag.models.routing import resolve_embedding_server_url

        import os

        use_http = bool(
            resolve_embedding_server_url(selected_model)
            or os.getenv("EMBEDDING_SERVER_URL", "").strip()
        )
        log.info(f"[vectorstore] Loading embedding model: {selected_model} (http={use_http})")
        try:
            if use_http:
                from local_rag.providers.embedding.http_inference import HttpEmbeddingProvider

                provider = HttpEmbeddingProvider(selected_model)
                self._embed_fn_doc, self._embed_fn_query = load_provider_embedding_functions(
                    provider,
                    embedding_model=selected_model,
                )
                log.info("[vectorstore] HTTP embedding provider configured (no local torch load).")
            else:
                from sentence_transformers import SentenceTransformer
                from local_rag.embeddings.registry import effective_embedding_model

                load_ref = effective_embedding_model(selected_model)
                shared_st_model = SentenceTransformer(
                    load_ref, trust_remote_code=True, **hf_model_kwargs(),
                )
                fam = _resolve_local_embedding_family(selected_model)
                log.info(f"[vectorstore] Local embedding model loaded (family={fam}).")
                self._embed_fn_doc, self._embed_fn_query = load_embedding_functions(
                    shared_st_model,
                    embedding_model=selected_model,
                )
            from local_rag.vectorstore.chroma_client import create_chroma_client

            client = create_chroma_client(path=str(config.active_vector_db_path()))
            self._collection = open_or_create_collection(client, self._embed_fn_doc)
            mismatch = validate_stored_dimensions(
                self._collection,
                self._embed_fn_query,
                selected_model,
            )
            if mismatch:
                from local_rag.ingest.errors import DimensionMismatch

                self._dimension_mismatch_message = mismatch
                self._models_loaded = False
                raise DimensionMismatch(mismatch)
            warn_hnsw_space(self._collection)
            self._bm25_payload = resolve_bm25_store().load_payload(config.active_vector_db_path())
            if self._bm25_payload is None:
                self._bm25_payload = load_bm25_payload(config.active_vector_db_path())
            if self._bm25_payload:
                log.info("[vectorstore] Loaded BM25 sparse index.")
            else:
                log.info("[vectorstore] BM25 index not found. Will work without sparse search.")
            self._source_files = list_source_files(self._collection)
            self._models_loaded = True
            self._bound_fingerprint = self._binding_fingerprint()
            elapsed = time.perf_counter() - t0
            chunk_count = self._collection.count() if self._collection else 0
            log.info(f"[vectorstore] Ready in {elapsed:.1f}s — {chunk_count} chunks")
            mark_kb_revision_synced()
            return True
        except Exception as e:
            from local_rag.ingest.errors import DimensionMismatch

            if isinstance(e, DimensionMismatch):
                raise
            if is_hf_offline():
                log.error(f"[vectorstore] {offline_load_error_hint(selected_model)}")
            log.error(f"[vectorstore] Unexpected load error: {e}")
            return False

    def status(self) -> KBStatus:
        if not self.is_ready():
            return KBStatus(
                ready=False,
                chunk_count=0,
                source_files=[],
                embedding_model=self._selected_embedding_model,
                db_path=str(config.active_vector_db_path()),
                collection_name=config.active_collection_name(),
                message=self._dimension_mismatch_message or (
                    "Knowledge base not loaded. Upload documents via the UI and run ingest."
                ),
            )
        count = self._collection.count()
        return KBStatus(
            ready=True,
            chunk_count=count,
            source_files=self._source_files,
            embedding_model=self._selected_embedding_model,
            db_path=str(config.active_vector_db_path()),
            collection_name=config.active_collection_name(),
        )

    def search_collection(self, query_texts: list[str], n_results: int,
                          where: dict | None = None) -> dict:
        with self._lock:
            return self._search_collection_unlocked(query_texts, n_results, where)

    def _search_collection_unlocked(self, query_texts: list[str], n_results: int,
                                    where: dict | None = None) -> dict:
        query_embeddings = self._embed_fn_query(query_texts)
        kwargs = {
            "query_embeddings": query_embeddings,
            "n_results": n_results,
            "include": ["documents", "metadatas", "distances"],
        }
        if where:
            kwargs["where"] = where
        try:
            return self._collection.query(**kwargs)
        except (
            chromadb.errors.NotFoundError,
            chromadb.errors.InternalError,
            ValueError,
        ) as err:
            log.warning(
                f"[vectorstore] Chroma query failed (collection recreated or stale handle?): {err} "
                "— reloading from disk once."
            )
            if self.load(force=True):
                query_embeddings = self._embed_fn_query(query_texts)
                kwargs["query_embeddings"] = query_embeddings
                return self._collection.query(**kwargs)
            raise

    def search_bm25(
        self,
        query: str,
        n_results: int,
        where: dict | None = None,
    ) -> list[SearchResult]:
        with self._lock:
            return search_bm25_payload(self._bm25_payload, query, n_results, where=where)

    def count(self) -> int:
        with self._lock:
            if self._collection is None:
                return 0
            return self._collection.count()

    def delete_by_source(self, source: str) -> int:
        with self._lock:
            if self._collection is None:
                return 0
            before = self._collection.count()
            self._collection.delete(where={"source": {"$eq": source}})
            after = self._collection.count()
            return max(0, before - after)

    def reset_binding(self) -> None:
        with self._lock:
            self._collection = None
            self._bm25_payload = None
            self._source_files = []
            self._models_loaded = False
            self._bound_fingerprint = None
            self._embed_fn_doc = None
            self._embed_fn_query = None

    def rebuild_bm25_sidecar(self) -> None:
        with self._lock:
            if self._collection is None:
                return
            from local_rag.index.bm25_store import rebuild_bm25_from_collection
            rebuild_bm25_from_collection(
                self._collection,
                db_path=config.active_vector_db_path(),
            )
            self._source_files = list_source_files(self._collection)
            mark_kb_revision_synced()

    def refresh_sidecars(self) -> bool:
        with self._lock:
            if self._can_refresh_in_place():
                return self._refresh_sidecars_unlocked()
            return False

    def list_metadata_values(self, field: str, *, limit: int = 200) -> list[str]:
        from local_rag.index.metadata_values import list_metadata_field_values

        with self._lock:
            if not self._models_loaded or self._collection is None:
                return []
            return list_metadata_field_values(self._collection, field, limit=limit)
