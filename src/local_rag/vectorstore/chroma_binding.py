"""ChromaDB + BM25 binding lifecycle for a single runtime snapshot."""

from __future__ import annotations

import threading
import time

import chromadb

from local_rag import config
from local_rag.index.bm25_store import load_bm25_payload, search_bm25_payload
from local_rag.index.embedding_functions import (
    get_selected_embedding_model,
)
from local_rag.index.types import KBStatus, SearchResult
from local_rag.logger import log
from local_rag.vectorstore.chroma_load import (
    list_source_files,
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
        self._bound_fingerprint: tuple[str, str, str, str] | None = None

    def is_ready(self) -> bool:
        with self._lock:
            return self._models_loaded and self._collection is not None

    def _binding_fingerprint(self) -> tuple[str, str, str, str]:
        return (
            config.active_tenant() or "",
            config.active_database() or "",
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

        bm25_dir = config.active_bm25_path()
        self._bm25_payload = resolve_bm25_store().load_payload(bm25_dir)
        if self._bm25_payload is None:
            self._bm25_payload = load_bm25_payload(bm25_dir)
        self._source_files = list_source_files(self._collection)
        mark_kb_revision_synced()
        return True

    def _load_unlocked(self) -> bool:
        t0 = time.perf_counter()
        selected_model = get_selected_embedding_model()
        self._selected_embedding_model = selected_model
        self._dimension_mismatch_message = ""
        from local_rag.index.bm25_store_backend import resolve_bm25_store
        from local_rag.models.routing import embedding_inference_configured
        from local_rag.providers.factory import build_embedding_provider_for_model

        if not embedding_inference_configured(selected_model):
            raise RuntimeError(
                f"Embedding inference is not configured for model '{selected_model}'. "
                "Set EMBEDDING_SERVER_URL / catalog server env, or JINA_API_KEY with "
                "EMBEDDING_INFERENCE_PROVIDER=jina_cloud."
            )
        log.info("[vectorstore] embedding provider: %s", selected_model)
        try:
            provider = build_embedding_provider_for_model(selected_model)
            self._embed_fn_doc, self._embed_fn_query = load_provider_embedding_functions(
                provider,
                embedding_model=selected_model,
            )
            from local_rag.vectorstore.chroma_client import create_chroma_client

            client = create_chroma_client(
                tenant=config.active_tenant(),
                database=config.active_database(),
            )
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
            bm25_dir = config.active_bm25_path()
            self._bm25_payload = resolve_bm25_store().load_payload(bm25_dir)
            if self._bm25_payload is None:
                self._bm25_payload = load_bm25_payload(bm25_dir)
            if self._bm25_payload:
                log.info("[vectorstore] Loaded BM25 sparse index.")
            else:
                log.info("[vectorstore] BM25 index not found. Will work without sparse search.")
            self._source_files = list_source_files(self._collection)
            self._models_loaded = True
            self._bound_fingerprint = self._binding_fingerprint()
            elapsed = time.perf_counter() - t0
            chunk_count = self._collection.count() if self._collection else 0
            log.info("[vectorstore] Ready in %.1fs — %d chunks", elapsed, chunk_count)
            mark_kb_revision_synced()
            return True
        except Exception as e:
            from local_rag.ingest.errors import DimensionMismatch

            if isinstance(e, DimensionMismatch):
                raise
            log.error("[vectorstore] Unexpected load error: %s", e)
            return False

    def _clear_binding_unlocked(self) -> None:
        self._collection = None
        self._bm25_payload = None
        self._source_files = []
        self._models_loaded = False
        self._bound_fingerprint = None
        self._embed_fn_doc = None
        self._embed_fn_query = None

    def _safe_collection_count_unlocked(self) -> int | None:
        """Return chunk count, reloading once; None if the Chroma collection is gone."""
        if self._collection is None:
            return None
        try:
            return self._collection.count()
        except (chromadb.errors.NotFoundError, chromadb.errors.InternalError) as err:
            log.warning(
                "[vectorstore] Stale Chroma collection %s on count: %s — reloading binding.",
                config.active_collection_name(),
                err,
            )
            if self._load_unlocked():
                try:
                    return self._collection.count()
                except (chromadb.errors.NotFoundError, chromadb.errors.InternalError):
                    pass
            self._clear_binding_unlocked()
            return None

    def status(self) -> KBStatus:
        with self._lock:
            if not self._models_loaded or self._collection is None:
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
            count = self._safe_collection_count_unlocked()
            if count is None:
                return KBStatus(
                    ready=False,
                    chunk_count=0,
                    source_files=[],
                    embedding_model=self._selected_embedding_model,
                    db_path=str(config.active_vector_db_path()),
                    collection_name=config.active_collection_name(),
                    message=(
                        "Knowledge base collection is missing on the vector store "
                        "(reset or not yet ingested). Run ingest to rebuild the index."
                    ),
                )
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
        from local_rag.index.legacy_metadata import repair_chroma_collection

        collection_name = str(getattr(self._collection, "name", "") or config.active_collection_name())
        repair_chroma_collection(self._collection, cache_key=f"chroma-binding:{collection_name}")
        try:
            return self._collection.query(**kwargs)
        except (
            chromadb.errors.NotFoundError,
            chromadb.errors.InternalError,
            ValueError,
        ) as err:
            log.warning(
                "[vectorstore] Chroma query failed for collection %s (recreated or stale handle?): %s "
                "— reloading from disk once.",
                config.active_collection_name(),
                err,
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
            value = self._safe_collection_count_unlocked()
            return value if value is not None else 0

    def delete_by_source(self, source: str) -> int:
        with self._lock:
            if self._collection is None:
                return 0
            before = self._collection.count()
            where: dict = {"source": {"$eq": source}}
            from local_rag.org.context import get_active_org_id

            org_id = (get_active_org_id() or "").strip()
            if org_id:
                where = {"$and": [where, {"org_id": {"$eq": org_id}}]}
            self._collection.delete(where=where)
            after = self._collection.count()
            return max(0, before - after)

    def reset_binding(self) -> None:
        with self._lock:
            self._clear_binding_unlocked()

    def rebuild_bm25_sidecar(self) -> None:
        with self._lock:
            if self._collection is None:
                return
            from local_rag.index.bm25_store import rebuild_bm25_from_collection
            rebuild_bm25_from_collection(
                self._collection,
                db_path=config.active_bm25_path(),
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
