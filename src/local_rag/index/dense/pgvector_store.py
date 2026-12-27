"""Postgres pgvector dense store."""

from __future__ import annotations

from local_rag.db.rls import commit_preserving_rls

import json
import os
from typing import Any

from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.engines._helpers import payload_org_id, require_non_empty_org_id
from local_rag.index.filters import (
    IndexFilter,
    assert_filter_org_compatible,
    org_id_from_index_filter,
)
from local_rag.index.filters_pgvector import translate_index_filter_to_sql
from local_rag.index.bm25_store import decode_stored_hit
from local_rag.index.parent_child import search_result_from_stored_hit
from local_rag.index.types import SearchResult
from local_rag.index.vector_validation import (
    validate_parallel_lengths,
    validate_sql_identifier,
    validate_vector,
    validate_vector_batch,
)
from local_rag.ingest.source_key import source_lookup_keys
from local_rag.org.isolation import OrgIsolationError
from local_rag.runtime_config.access import active_rag_config


def validate_pgvector_table_name(name: str) -> str:
    """Reject table names that cannot be interpolated as a SQL identifier."""
    return validate_sql_identifier(name, label="pgvector table name")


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
    from local_rag.runtime_config.snapshot import get_scoped_request_snapshot

    snap = get_scoped_request_snapshot()
    if snap is not None:
        return snap.active_collection_name()
    return active_rag_config().active_collection_name()


def _embedding_model_name() -> str:
    from local_rag.runtime_config.snapshot import get_scoped_request_snapshot

    snap = get_scoped_request_snapshot()
    if snap is not None:
        model = snap.get("EMBEDDING_MODEL", "").strip()
        if model:
            return model
    return active_rag_config().models.embedding_model


def resolve_pgvector_org_id(
    *,
    org_id: str | None = None,
    filters: IndexFilter = None,
    operation: str = "pgvector_dense_store",
) -> str:
    """Resolve tenant org_id from explicit arg, filter AST, or active request context."""
    if org_id is not None:
        oid = require_non_empty_org_id((org_id or "").strip(), operation=operation)
        assert_filter_org_compatible(oid, filters)
        return oid
    from_filter = org_id_from_index_filter(filters)
    if from_filter:
        oid = require_non_empty_org_id(from_filter, operation=operation)
        assert_filter_org_compatible(oid, filters)
        return oid
    from local_rag.org.context import get_active_org_id

    oid = require_non_empty_org_id(get_active_org_id() or "", operation=operation)
    assert_filter_org_compatible(oid, filters)
    return oid


class PgVectorDenseStore:
    """Dense vector persistence in Postgres pgvector."""

    def __init__(self, *, table: str, collection: str, embedding_model: str) -> None:
        self._table = validate_pgvector_table_name(table)
        self._collection = collection
        self._embedding_model = embedding_model
        self._dimension: int | None = None

    @classmethod
    def from_runtime_config(
        cls,
        *,
        catalog_row=None,
        org_id: str | None = None,
    ) -> PgVectorDenseStore:
        from local_rag.org.context import get_active_org_id

        oid = (org_id or "").strip() or get_active_org_id()
        return cls(
            table=_table_name(org_id=oid),
            collection=_collection_name(),
            embedding_model=_embedding_model_name(),
        )

    def _connection(self, *, org_id: str | None = None):
        from local_rag.db.pgvector_pool import get_pgvector_connection

        if org_id is not None:
            return get_pgvector_connection(org_id=org_id)
        return get_pgvector_connection()

    def _embedding_provider(self):
        from local_rag.providers.factory import build_embedding_provider_for_model

        return build_embedding_provider_for_model(self._embedding_model)

    def _vector_literal(self, embedding: list[float]) -> str:
        checked = validate_vector(embedding, label="embedding")
        return "[" + ",".join(str(v) for v in checked) + "]"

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
        capped = max(1, int(batch_size))
        offset = 0
        while True:
            with self._connection(org_id=oid) as conn:
                rows = conn.execute(
                    f"""
                    SELECT chunk_id, document_text, metadata
                    FROM {self._table}
                    WHERE collection = %s AND org_id = %s
                    ORDER BY chunk_id
                    LIMIT %s OFFSET %s
                    """,
                    (self._collection, oid, capped, offset),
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
            if len(rows) < capped:
                break
            offset += len(rows)

    def count(self, *, org_id: str | None = None) -> int:
        oid = resolve_pgvector_org_id(org_id=org_id, operation="count")
        with self._connection(org_id=oid) as conn:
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
        with self._connection(org_id=oid) as conn:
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
        if not documents and not ids and not metadatas:
            return
        validate_parallel_lengths(ids=ids, documents=documents, metadatas=metadatas)
        coerced_rows = [coerce_metadata_row(meta) for meta in metadatas]
        batch_org_id = payload_org_id(coerced_rows[0])
        for index, row in enumerate(coerced_rows):
            row_org = payload_org_id(row)
            if row_org != batch_org_id:
                raise OrgIsolationError(
                    f"cross-org upsert blocked in pgvector dense store at index {index}"
                )
            row["org_id"] = batch_org_id
            if self._embedding_model and not row.get("embedding_model"):
                row["embedding_model"] = self._embedding_model
        provider = self._embedding_provider()
        raw_vectors = provider.embed_documents(documents)
        validate_parallel_lengths(ids=ids, vectors=raw_vectors)
        vectors, embedding_dim = validate_vector_batch(raw_vectors, expected_dim=self._dimension)
        if self._dimension is None and embedding_dim > 0:
            self._dimension = embedding_dim
        with self._connection(org_id=batch_org_id) as conn:
            for chunk_id, doc, row, vector in zip(ids, documents, coerced_rows, vectors):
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
                        batch_org_id,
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
            commit_preserving_rls(conn)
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
        with self._connection(org_id=oid) as conn:
            conn.execute(
                f"DELETE FROM {self._table} WHERE collection = %s AND org_id = %s AND chunk_id = ANY(%s)",
                (self._collection, oid, ids),
            )
            commit_preserving_rls(conn)

    def delete_by_source(self, source: str, *, org_id: str | None = None) -> int:
        oid = resolve_pgvector_org_id(org_id=org_id, operation="delete_by_source")
        with self._connection(org_id=oid) as conn:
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
            commit_preserving_rls(conn)
        return int(row[0]) if row else 0

    def wipe_collection(self, *, org_id: str | None = None) -> int:
        """Delete all chunks for the active collection and org scope."""
        oid = resolve_pgvector_org_id(org_id=org_id, operation="wipe_collection")
        with self._connection(org_id=oid) as conn:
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
            commit_preserving_rls(conn)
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
        if top_k <= 0:
            return []
        provider = self._embedding_provider()
        vector = validate_vector(provider.embed_query(query), label="query embedding")
        dim = len(vector)
        where_sql, params = translate_index_filter_to_sql(filters, table_alias="c")
        vector_literal = self._vector_literal(vector)
        sql = f"""
            SELECT c.chunk_id, c.document_text, c.metadata,
                   1 - (c.embedding::vector({dim}) <=> %s::vector({dim})) AS score
            FROM {self._table} c
            WHERE c.collection = %s AND c.org_id = %s AND c.embedding_dim = %s AND ({where_sql})
            ORDER BY c.embedding::vector({dim}) <=> %s::vector({dim})
            LIMIT %s
        """
        bind = [vector_literal, self._collection, oid, dim, *params, vector_literal, top_k]
        hits: list[SearchResult] = []
        with self._connection(org_id=oid) as conn:
            rows = conn.execute(sql, bind).fetchall()
        for chunk_id, document, metadata, score in rows:
            meta = metadata if isinstance(metadata, dict) else json.loads(metadata or "{}")
            doc, meta = decode_stored_hit(str(document), meta)
            clamped = max(0.0, min(1.0, float(score or 0.0)))
            hits.append(search_result_from_stored_hit(
                doc,
                meta,
                chunk_id=str(chunk_id),
                vector_score=round(clamped, 4),
            ))
        return hits

    def update_metadatas_batch(
        self,
        ids: list[str],
        metadatas: list[dict[str, Any]],
        *,
        org_id: str | None = None,
    ) -> int:
        """Update JSONB metadata for existing chunk ids within the org/collection slice."""
        if not ids and not metadatas:
            return 0
        validate_parallel_lengths(ids=ids, metadatas=metadatas)
        oid = resolve_pgvector_org_id(org_id=org_id, operation="update_metadatas_batch")
        prepared: list[tuple[str, dict[str, Any], str]] = []
        for chunk_id, meta in zip(ids, metadatas):
            row = coerce_metadata_row(meta)
            row_org = str(row.get("org_id") or "").strip()
            if row_org and row_org != oid:
                raise OrgIsolationError("cross-org metadata update blocked in pgvector dense store")
            row["org_id"] = oid
            project_id = str(row.get("project_id") or "")
            prepared.append((chunk_id, row, project_id))
        updated = 0
        with self._connection(org_id=oid) as conn:
            for chunk_id, row, project_id in prepared:
                res = conn.execute(
                    f"""
                    UPDATE {self._table}
                    SET metadata = %s::jsonb,
                        project_id = CASE WHEN %s <> '' THEN %s ELSE project_id END
                    WHERE collection = %s AND org_id = %s AND chunk_id = %s
                    """,
                    (json.dumps(row), project_id, project_id, self._collection, oid, chunk_id),
                )
                updated += int(getattr(res, "rowcount", 0) or 0)
            commit_preserving_rls(conn)
        return updated
