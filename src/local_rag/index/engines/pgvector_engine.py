"""PostgreSQL pgvector VectorEngine driver."""

from __future__ import annotations

from local_rag.db.rls import commit_preserving_rls

import json
import os
from collections.abc import Iterator
from typing import Any

from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.engines._helpers import (
    chunk_id_from_payload,
    merge_org_filter,
    metadata_json,
    payload_org_id,
    require_non_empty_org_id,
    run_with_retry,
    split_pgvector_metadata,
    vector_literal,
)
from local_rag.index.filters_pgvector import translate_index_filter_to_sql
from local_rag.index.vector_engine import VectorEngine
from local_rag.index.vector_validation import validate_vector_batch
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError

_COLLECTION_NAME_REQUIRED = "collection_name is required"


def _write_pgvector_row(
    conn: Any,
    *,
    table: str,
    collection_name: str,
    index: int,
    doc: str,
    vector: list[float],
    raw_payload: dict[str, Any],
    expected_dimension: int | None,
    batch_org_id: str,
) -> tuple[str, int]:
    if expected_dimension is not None and len(vector) != expected_dimension:
        raise ValueError(
            f"vector dimension mismatch at index {index}: "
            f"expected {expected_dimension}, got {len(vector)}"
        )
    payload = dict(raw_payload)
    oid = payload_org_id(payload)
    if oid != batch_org_id:
        raise OrgIsolationError(f"cross-org upsert blocked at payload index {index}")
    chunk_id = chunk_id_from_payload(payload, index=index)
    table_fields, json_meta = split_pgvector_metadata(payload)
    row = coerce_metadata_row({**table_fields, **json_meta})
    row["org_id"] = batch_org_id
    project_id = str(row.get("project_id") or "")
    source = str(row.get("source") or "")
    content_hash = str(row.get("content_hash") or "")
    row_dim = len(vector)
    conn.execute(
        f"""
        INSERT INTO {table} (
            chunk_id, org_id, project_id, collection, source,
            document_text, embedding, metadata, content_hash, embedding_dim
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s::vector, %s::jsonb, %s, %s
        )
        ON CONFLICT (org_id, chunk_id) DO UPDATE SET
            org_id = EXCLUDED.org_id,
            project_id = EXCLUDED.project_id,
            collection = EXCLUDED.collection,
            source = EXCLUDED.source,
            document_text = EXCLUDED.document_text,
            embedding = EXCLUDED.embedding,
            metadata = EXCLUDED.metadata,
            content_hash = EXCLUDED.content_hash,
            embedding_dim = EXCLUDED.embedding_dim,
            ingested_at = NOW()
        """,
        (
            chunk_id,
            batch_org_id,
            project_id,
            collection_name,
            source,
            doc,
            vector_literal(vector),
            metadata_json(row),
            content_hash,
            row_dim,
        ),
    )
    return batch_org_id, row_dim


def _upsert_pgvector_rows(
    conn: Any,
    *,
    table: str,
    collection_name: str,
    documents: list[str],
    vectors: list[list[float]],
    payloads: list[dict[str, Any]],
    expected_dimension: int | None,
    batch_org_id: str,
) -> tuple[int, str, int]:
    written = 0
    batch_dim = 0
    for index, (doc, vector, raw_payload) in enumerate(zip(documents, vectors, payloads)):
        _oid, row_dim = _write_pgvector_row(
            conn,
            table=table,
            collection_name=collection_name,
            index=index,
            doc=doc,
            vector=vector,
            raw_payload=raw_payload,
            expected_dimension=expected_dimension,
            batch_org_id=batch_org_id,
        )
        if batch_dim <= 0:
            batch_dim = row_dim
        written += 1
    return written, batch_org_id, batch_dim


def _default_table() -> str:
    from local_rag.index.dense.pgvector_store import validate_pgvector_table_name

    return validate_pgvector_table_name(os.getenv("PGVECTOR_TABLE", "kb_chunks").strip() or "kb_chunks")


def _validate_upsert_batch(
    collection_name: str,
    vectors: list[list[float]],
    documents: list[str],
    payloads: list[dict[str, Any]],
) -> tuple[str, int, str]:
    name = (collection_name or "").strip()
    if not name:
        raise ValueError(_COLLECTION_NAME_REQUIRED)
    count = len(vectors)
    if count != len(documents) or count != len(payloads):
        raise ValueError("vectors, documents, and payloads must have equal length")
    if count == 0:
        return name, 0, ""
    batch_org_id = payload_org_id(payloads[0])
    for index, payload in enumerate(payloads):
        if payload_org_id(payload) != batch_org_id:
            raise OrgIsolationError(f"cross-org upsert blocked at payload index {index}")
    return name, count, batch_org_id


class PgVectorEngine(VectorEngine):
    """Direct SQL pgvector driver with org-scoped RLS queries and transactional upserts."""

    def __init__(self, *, table: str | None = None) -> None:
        from local_rag.index.dense.pgvector_store import validate_pgvector_table_name

        self._table = validate_pgvector_table_name(table) if table else _default_table()
        self._expected_dimension: int | None = None

    def _connection(self, *, org_id: str | None = None):
        from local_rag.db.pgvector_pool import get_pgvector_connection

        if org_id is not None:
            return get_pgvector_connection(org_id=org_id)
        return get_pgvector_connection()

    def is_ready(self) -> bool:
        from local_rag.db.pgvector_pool import is_pgvector_dsn_configured

        if not is_pgvector_dsn_configured():
            return False

        def _probe() -> bool:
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

        try:
            return run_with_retry("is_ready", _probe)
        except Exception as exc:
            log.warning("[pgvector_engine] readiness probe failed error=%s", exc)
            return False

    def create_collection(self, collection_name: str, dimension: int) -> bool:
        name = (collection_name or "").strip()
        if not name:
            raise ValueError(_COLLECTION_NAME_REQUIRED)
        if dimension <= 0:
            raise ValueError("dimension must be positive")

        def _create() -> bool:
            with self._connection() as conn:
                conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
                commit_preserving_rls(conn)
            self._expected_dimension = dimension
            log.info(
                "[pgvector_engine] collection ready collection=%s dimension=%d table=%s",
                name,
                dimension,
                self._table,
            )
            return True

        return run_with_retry("create_collection", _create, collection_name=name)

    def upsert(
        self,
        collection_name: str,
        vectors: list[list[float]],
        documents: list[str],
        payloads: list[dict[str, Any]],
    ) -> int:
        name, count, batch_org_id = _validate_upsert_batch(collection_name, vectors, documents, payloads)
        if count == 0:
            return 0
        cleaned_vectors, dim = validate_vector_batch(vectors, expected_dim=self._expected_dimension)
        if self._expected_dimension is None and dim > 0:
            self._expected_dimension = dim

        def _upsert_batch() -> int:
            with self._connection(org_id=batch_org_id) as conn:
                with conn.transaction():
                    written, oid, batch_dim = _upsert_pgvector_rows(
                        conn,
                        table=self._table,
                        collection_name=name,
                        documents=documents,
                        vectors=cleaned_vectors,
                        payloads=payloads,
                        expected_dimension=self._expected_dimension,
                        batch_org_id=batch_org_id,
                    )
            if oid and batch_dim > 0:
                from local_rag.index.dense.pgvector_hnsw import ensure_hnsw_index_for_slice

                ensure_hnsw_index_for_slice(
                    table=self._table,
                    collection=name,
                    org_id=oid,
                    embedding_dim=batch_dim,
                    embedding_model="",
                )
            log.info(
                "[pgvector_engine] upsert complete collection=%s org_id=%s rows=%d",
                name,
                batch_org_id,
                written,
            )
            return written

        return run_with_retry("upsert", _upsert_batch, collection_name=name, org_id=batch_org_id)

    def query(
        self,
        collection_name: str,
        vector: list[float],
        top_k: int,
        org_id: str,
        filter_dict: dict[str, Any],
    ) -> list[dict[str, Any]]:
        name = (collection_name or "").strip()
        oid = require_non_empty_org_id(org_id, operation="query")
        if not name:
            raise ValueError(_COLLECTION_NAME_REQUIRED)
        if top_k <= 0:
            return []
        merged = merge_org_filter(oid, filter_dict or {})
        where_sql, params = translate_index_filter_to_sql(merged, table_alias="c")
        vector_lit = vector_literal(vector)

        def _query() -> list[dict[str, Any]]:
            sql = f"""
                SELECT c.chunk_id, c.document_text, c.metadata,
                       1 - (c.embedding <=> %s::vector) AS score
                FROM {self._table} c
                WHERE c.collection = %s AND c.org_id = %s AND ({where_sql})
                ORDER BY c.embedding <=> %s::vector
                LIMIT %s
            """
            bind = [vector_lit, name, oid, *params, vector_lit, top_k]
            hits: list[dict[str, Any]] = []
            with self._connection(org_id=oid) as conn:
                rows = conn.execute(sql, bind).fetchall()
            for chunk_id, document, metadata, score in rows:
                meta = metadata if isinstance(metadata, dict) else json.loads(metadata or "{}")
                flat = coerce_metadata_row(meta)
                flat["org_id"] = oid
                flat["chunk_id"] = str(chunk_id)
                hits.append({
                    "id": str(chunk_id),
                    "document": str(document),
                    "score": round(float(score or 0.0), 4),
                    "payload": flat,
                })
            return hits

        return run_with_retry("query", _query, collection_name=name, org_id=oid)

    def count(self, collection_name: str, org_id: str) -> int:
        name = (collection_name or "").strip()
        if not name:
            raise ValueError(_COLLECTION_NAME_REQUIRED)
        oid = require_non_empty_org_id(org_id, operation="count")

        def _count() -> int:
            with self._connection(org_id=oid) as conn:
                row = conn.execute(
                    f"""
                    SELECT COUNT(*) FROM {self._table}
                    WHERE collection = %s AND org_id = %s
                    """,
                    (name, oid),
                ).fetchone()
            return int(row[0]) if row else 0

        return run_with_retry("count", _count, collection_name=name, org_id=oid)

    def iter_batches(
        self,
        collection_name: str,
        org_id: str,
        batch_size: int = 2000,
    ) -> Iterator[tuple[list[str], list[list[float]], list[str], list[dict[str, Any]]]]:
        name = (collection_name or "").strip()
        if not name:
            raise ValueError(_COLLECTION_NAME_REQUIRED)
        oid = require_non_empty_org_id(org_id, operation="iter_batches")
        capped = max(1, int(batch_size))
        offset = 0
        while True:
            with self._connection(org_id=oid) as conn:
                rows = conn.execute(
                    f"""
                    SELECT chunk_id, document_text, embedding::text, metadata,
                           org_id, project_id, source, content_hash
                    FROM {self._table}
                    WHERE collection = %s AND org_id = %s
                    ORDER BY chunk_id
                    LIMIT %s OFFSET %s
                    """,
                    (name, oid, capped, offset),
                ).fetchall()
            if not rows:
                break
            yield _pgvector_batch_from_rows(rows, oid)
            if len(rows) < capped:
                break
            offset += len(rows)


def _pgvector_batch_from_rows(
    rows: list[tuple[Any, ...]],
    oid: str,
) -> tuple[list[str], list[list[float]], list[str], list[dict[str, Any]]]:
    ids: list[str] = []
    vectors: list[list[float]] = []
    docs: list[str] = []
    payloads: list[dict[str, Any]] = []
    for chunk_id, document, embedding_text, metadata, row_org, project_id, source, content_hash in rows:
        ids.append(str(chunk_id))
        docs.append(str(document))
        meta = metadata if isinstance(metadata, dict) else json.loads(metadata or "{}")
        flat = coerce_metadata_row(meta)
        flat["chunk_id"] = str(chunk_id)
        flat["org_id"] = str(row_org or oid)
        flat["project_id"] = str(project_id or "")
        flat["source"] = str(source or "")
        flat["content_hash"] = str(content_hash or "")
        payloads.append(flat)
        vectors.append(_parse_vector_text(str(embedding_text)))
    return ids, vectors, docs, payloads


def _parse_vector_text(raw: str) -> list[float]:
    text = raw.strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    if not text:
        return []
    return [float(part.strip()) for part in text.split(",") if part.strip()]
