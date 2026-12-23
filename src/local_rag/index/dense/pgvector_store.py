"""Postgres pgvector dense store."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.engines._helpers import payload_org_id, require_non_empty_org_id
from local_rag.index.filters import IndexFilter, org_id_from_index_filter
from local_rag.index.filters_pgvector import translate_index_filter_to_sql
from local_rag.index.parent_child import search_result_from_stored_hit
from local_rag.index.types import SearchResult
from local_rag.ingest.source_key import source_lookup_keys
from local_rag.runtime_config.access import active_rag_config

_TABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def validate_pgvector_table_name(name: str) -> str:
    """Reject table names that cannot be interpolated as a SQL identifier."""
    text = str(name or "").strip()
    if not _TABLE_NAME.fullmatch(text):
        raise ValueError(f"Invalid pgvector table name: {name!r}")
    return text


def _table_name(*, org_id: str | None = None) -> str:
    from local_rag.db.vector_db_catalog_resolve import resolve_pgvector_table_from_catalog

    catalog_table = resolve_pgvector_table_from_catalog(org_id)
    if catalog_table:
        return validate_pgvector_table_name(catalog_table)
    from local_rag.runtime_config.state import get_request_manifest

    manifest = get_request_manifest()
    if manifest is not None:
        index = getattr(manifest, "index", None)
        if isinstance(index, dict):
            connection = index.get("connection") or {}
            if isinstance(connection, dict) and connection.get("table"):
                return validate_pgvector_table_name(str(connection["table"]))
    return validate_pgvector_table_name(os.getenv("PGVECTOR_TABLE", "kb_chunks").strip() or "kb_chunks")


def _collection_name() -> str:
    return active_rag_config().active_collection_name()


def resolve_pgvector_org_id(
    *,
    org_id: str | None = None,
    filters: IndexFilter = None,
    operation: str = "pgvector_dense_store",
) -> str:
    """Resolve tenant org_id from explicit arg, filter AST, or active request context."""
    if org_id is not None:
        return require_non_empty_org_id((org_id or "").strip(), operation=operation)
    from_filter = org_id_from_index_filter(filters)
    if from_filter:
        return require_non_empty_org_id(from_filter, operation=operation)
    from local_rag.org.context import get_active_org_id

    return require_non_empty_org_id(get_active_org_id() or "", operation=operation)


class PgVectorDenseStore:
    """Dense vector persistence in Postgres pgvector."""

    def __init__(self, *, table: str, collection: str, embedding_model: str) -> None:
        self._table = validate_pgvector_table_name(table)
        self._collection = collection
        self._embedding_model = embedding_model
        self._dimension: int | None = None

    @classmethod
    def from_runtime_config(cls, *, catalog_row=None) -> PgVectorDenseStore:
        from local_rag.org.context import get_active_org_id

        oid = get_active_org_id()
        cfg = active_rag_config()
        return cls(
            table=_table_name(org_id=oid),
            collection=cfg.active_collection_name(),
            embedding_model=cfg.models.embedding_model,
        )

    def _connection(self):
        from local_rag.db.pgvector_pool import get_pgvector_connection

        return get_pgvector_connection()

    def _embedding_provider(self):
        from local_rag.providers.factory import build_embedding_provider_for_model

        return build_embedding_provider_for_model(self._embedding_model)

    def _vector_literal(self, embedding: list[float]) -> str:
        return "[" + ",".join(str(float(v)) for v in embedding) + "]"

    def is_ready(self) -> bool:
        from local_rag.db.pgvector_pool import is_pgvector_dsn_configured

        if not is_pgvector_dsn_configured():
            return False
        try:
            with self._connection() as conn:
                row = conn.execute(
                    """
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name = %s
                    """,
                    (self._table,),
                ).fetchone()
            return row is not None
        except Exception:
            return False

    def iter_all_chunks(
        self,
        *,
        org_id: str | None = None,
        batch_size: int = 5000,
    ):
        oid = resolve_pgvector_org_id(org_id=org_id, operation="iter_all_chunks")
        offset = 0
        while True:
            with self._connection() as conn:
                rows = conn.execute(
                    f"""
                    SELECT chunk_id, document_text, metadata
                    FROM {self._table}
                    WHERE collection = %s AND org_id = %s
                    ORDER BY chunk_id
                    LIMIT %s OFFSET %s
                    """,
                    (self._collection, oid, batch_size, offset),
                ).fetchall()
            if not rows:
                break
            ids: list[str] = []
            docs: list[str] = []
            metas: list[dict] = []
            for chunk_id, document, metadata in rows:
                ids.append(str(chunk_id))
                docs.append(str(document))
                meta = metadata if isinstance(metadata, dict) else json.loads(metadata or "{}")
                metas.append(meta)
            yield ids, docs, metas
            if len(rows) < batch_size:
                break
            offset += len(rows)

    def count(self, *, org_id: str | None = None) -> int:
        oid = resolve_pgvector_org_id(org_id=org_id, operation="count")
        with self._connection() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) FROM {self._table} WHERE collection = %s AND org_id = %s",
                (self._collection, oid),
            ).fetchone()
        return int(row[0]) if row else 0

    def get_chunks_for_source(
        self,
        source: str,
        *,
        org_id: str | None = None,
    ) -> tuple[list[str], list[dict]]:
        oid = resolve_pgvector_org_id(org_id=org_id, operation="get_chunks_for_source")
        all_ids: list[str] = []
        all_metas: list[dict] = []
        seen: set[str] = set()
        with self._connection() as conn:
            for lookup in source_lookup_keys(source):
                rows = conn.execute(
                    f"""
                    SELECT chunk_id, metadata
                    FROM {self._table}
                    WHERE collection = %s AND org_id = %s AND source = %s
                    """,
                    (self._collection, oid, lookup),
                ).fetchall()
                for chunk_id, metadata in rows:
                    if chunk_id not in seen:
                        seen.add(chunk_id)
                        all_ids.append(str(chunk_id))
                        meta = metadata if isinstance(metadata, dict) else json.loads(metadata or "{}")
                        all_metas.append(meta)
        return all_ids, all_metas

    def upsert_batch(
        self,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict],
    ) -> None:
        if not documents:
            return
        provider = self._embedding_provider()
        vectors = provider.embed_documents(documents)
        embedding_dim = len(vectors[0]) if vectors else 0
        batch_org_id = ""
        with self._connection() as conn:
            for chunk_id, doc, meta, vector in zip(ids, documents, metadatas, vectors):
                row = coerce_metadata_row(meta)
                org_id = payload_org_id(row)
                if not batch_org_id:
                    batch_org_id = org_id
                project_id = str(row.get("project_id") or "")
                source = str(row.get("source") or "")
                content_hash = str(row.get("content_hash") or "")
                row_dim = len(vector)
                conn.execute(
                    f"""
                    INSERT INTO {self._table} (
                        chunk_id, org_id, project_id, collection, source,
                        document_text, embedding, metadata, content_hash, embedding_dim
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s::vector, %s::jsonb, %s, %s
                    )
                    ON CONFLICT (org_id, chunk_id) DO UPDATE SET
                        org_id = EXCLUDED.org_id,
                        project_id = EXCLUDED.project_id,
                        document_text = EXCLUDED.document_text,
                        embedding = EXCLUDED.embedding,
                        metadata = EXCLUDED.metadata,
                        content_hash = EXCLUDED.content_hash,
                        source = EXCLUDED.source,
                        embedding_dim = EXCLUDED.embedding_dim,
                        ingested_at = NOW()
                    """,
                    (
                        chunk_id,
                        org_id,
                        project_id,
                        self._collection,
                        source,
                        doc,
                        self._vector_literal(vector),
                        json.dumps(row),
                        content_hash,
                        row_dim,
                    ),
                )
            conn.commit()
        if batch_org_id and embedding_dim > 0:
            from local_rag.index.dense.pgvector_hnsw import ensure_hnsw_index_for_slice
            from local_rag.runtime_config.access import active_rag_config

            cfg = active_rag_config()
            ensure_hnsw_index_for_slice(
                table=self._table,
                collection=self._collection,
                org_id=batch_org_id,
                embedding_dim=embedding_dim,
                embedding_model=cfg.models.embedding_model,
            )

    def delete_by_ids(self, ids: list[str], *, org_id: str | None = None) -> None:
        if not ids:
            return
        oid = resolve_pgvector_org_id(org_id=org_id, operation="delete_by_ids")
        with self._connection() as conn:
            conn.execute(
                f"DELETE FROM {self._table} WHERE collection = %s AND org_id = %s AND chunk_id = ANY(%s)",
                (self._collection, oid, ids),
            )
            conn.commit()

    def delete_by_source(self, source: str, *, org_id: str | None = None) -> int:
        oid = resolve_pgvector_org_id(org_id=org_id, operation="delete_by_source")
        with self._connection() as conn:
            row = conn.execute(
                f"""
                WITH deleted AS (
                    DELETE FROM {self._table}
                    WHERE collection = %s AND org_id = %s AND source = %s
                    RETURNING 1
                )
                SELECT COUNT(*) FROM deleted
                """,
                (self._collection, oid, source),
            ).fetchone()
            conn.commit()
        return int(row[0]) if row else 0

    def wipe_collection(self, *, org_id: str | None = None) -> int:
        """Delete all chunks for the active collection and org scope."""
        oid = resolve_pgvector_org_id(org_id=org_id, operation="wipe_collection")
        with self._connection() as conn:
            row = conn.execute(
                f"""
                WITH deleted AS (
                    DELETE FROM {self._table}
                    WHERE collection = %s AND org_id = %s
                    RETURNING 1
                )
                SELECT COUNT(*) FROM deleted
                """,
                (self._collection, oid),
            ).fetchone()
            conn.commit()
        return int(row[0]) if row else 0

    def query_by_text(
        self,
        query: str,
        top_k: int,
        filters: IndexFilter = None,
        *,
        org_id: str | None = None,
    ) -> list[SearchResult]:
        oid = resolve_pgvector_org_id(org_id=org_id, filters=filters, operation="query_by_text")
        provider = self._embedding_provider()
        vector = provider.embed_query(query)
        where_sql, params = translate_index_filter_to_sql(filters, table_alias="c")
        vector_literal = self._vector_literal(vector)
        sql = f"""
            SELECT c.chunk_id, c.document_text, c.metadata,
                   1 - (c.embedding <=> %s::vector) AS score
            FROM {self._table} c
            WHERE c.collection = %s AND c.org_id = %s AND ({where_sql})
            ORDER BY c.embedding <=> %s::vector
            LIMIT %s
        """
        bind = [vector_literal, self._collection, oid, *params, vector_literal, top_k]
        hits: list[SearchResult] = []
        with self._connection() as conn:
            rows = conn.execute(sql, bind).fetchall()
        for chunk_id, document, metadata, score in rows:
            meta = metadata if isinstance(metadata, dict) else json.loads(metadata or "{}")
            hits.append(search_result_from_stored_hit(
                str(document),
                meta,
                chunk_id=str(chunk_id),
                vector_score=round(float(score or 0.0), 4),
            ))
        return hits
