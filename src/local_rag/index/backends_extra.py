"""pgvector and Qdrant index backends."""

from __future__ import annotations

from local_rag.index.types import KBStatus, SearchResult


def _run_backend_hybrid_search(
    query: str,
    *,
    top_n: int = 10,
    where: dict | None = None,
):
    from local_rag.index.hybrid_search import run_hybrid_search

    return run_hybrid_search(query, top_n=top_n, where=where)


class PgVectorBm25Backend:
    """Dense pgvector + filesystem BM25 sidecar."""

    def load(self) -> bool:
        from local_rag.index.dense.pgvector_store import PgVectorDenseStore

        return PgVectorDenseStore.from_runtime_config().is_ready()

    def is_ready(self) -> bool:
        return self.load()

    def status(self) -> KBStatus:
        from local_rag import config
        from local_rag.index.dense.pgvector_store import PgVectorDenseStore
        from local_rag.org.context import get_active_org_id

        store = PgVectorDenseStore.from_runtime_config()
        if not store.is_ready():
            return KBStatus(
                ready=False,
                chunk_count=0,
                source_files=[],
                embedding_model=config.EMBEDDING_MODEL,
                db_path="postgres",
                collection_name=store._collection,
                message="pgvector store not ready — check PGVECTOR_DSN and alembic_vector migration.",
            )
        org_id = (get_active_org_id() or "").strip()
        chunk_count = store.count(org_id=org_id) if org_id else 0
        source_files: list[str] = []
        if org_id:
            from local_rag.index.dense.source_listing import dense_source_files

            source_files = dense_source_files(
                "pgvector",
                collection=store._collection,
                org_id=org_id,
            )
        return KBStatus(
            ready=True,
            chunk_count=chunk_count,
            source_files=source_files,
            embedding_model=config.EMBEDDING_MODEL,
            db_path="postgres",
            collection_name=store._collection,
        )

    def hybrid_search(
        self,
        query: str,
        *,
        top_n: int = 10,
        where: dict | None = None,
    ) -> list[SearchResult]:
        return _run_backend_hybrid_search(query, top_n=top_n, where=where)


class QdrantBm25Backend:
    """Dense Qdrant + filesystem BM25 sidecar."""

    def load(self) -> bool:
        from local_rag.index.dense.qdrant_store import QdrantDenseStore

        return QdrantDenseStore.from_runtime_config().is_ready()

    def is_ready(self) -> bool:
        return self.load()

    def status(self) -> KBStatus:
        from local_rag import config
        from local_rag.index.dense.qdrant_store import QdrantDenseStore

        store = QdrantDenseStore.from_runtime_config()
        if not store.is_ready():
            return KBStatus(
                ready=False,
                chunk_count=0,
                source_files=[],
                embedding_model=config.EMBEDDING_MODEL,
                db_path=store._url,
                collection_name=store._collection,
                message="Qdrant store not ready — check QDRANT_URL and collection.",
            )
        from local_rag.index.dense.source_listing import dense_source_files
        from local_rag.org.context import get_active_org_id

        org_id = (get_active_org_id() or "").strip()
        source_files = (
            dense_source_files("qdrant", collection=store._collection, org_id=org_id)
            if org_id
            else []
        )
        return KBStatus(
            ready=True,
            chunk_count=store.count(org_id=org_id) if org_id else 0,
            source_files=source_files,
            embedding_model=config.EMBEDDING_MODEL,
            db_path=store._url,
            collection_name=store._collection,
        )

    def hybrid_search(
        self,
        query: str,
        *,
        top_n: int = 10,
        where: dict | None = None,
    ) -> list[SearchResult]:
        return _run_backend_hybrid_search(query, top_n=top_n, where=where)
