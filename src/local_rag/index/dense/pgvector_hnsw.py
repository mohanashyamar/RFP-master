"""Lazy partial HNSW index lifecycle for pgvector kb_chunks."""

from __future__ import annotations

import hashlib
from typing import Any

from psycopg import sql

from local_rag.index.engines._helpers import require_non_empty_org_id
from local_rag.index.vector_validation import validate_sql_identifier
from local_rag.logger import log

INDEX_PREFIX = "kb_hnsw_"
_STATUS_READY = "READY"
_STATUS_STALE = "STALE"
_STATUS_BUILDING = "BUILDING"


def index_name_for(collection: str, org_id: str, embedding_dim: int) -> str:
    """Stable Postgres index name for a (collection, org_id, dimension) slice."""
    key = f"{collection}\0{org_id}\0{embedding_dim}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return f"{INDEX_PREFIX}{digest}"


def _registry_table_exists(conn: Any) -> bool:
    row = conn.execute(
        """
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = 'kb_vector_indexes'
        """
    ).fetchone()
    return row is not None


def _upsert_registry_row(
    conn: Any,
    *,
    collection: str,
    org_id: str,
    embedding_dim: int,
    embedding_model: str,
    index_name: str,
    status: str,
) -> None:
    if not _registry_table_exists(conn):
        return
    conn.execute(
        """
        INSERT INTO kb_vector_indexes (
            collection, org_id, embedding_dim, embedding_model, index_name, status
        ) VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (collection, org_id, embedding_dim) DO UPDATE SET
            embedding_model = EXCLUDED.embedding_model,
            index_name = EXCLUDED.index_name,
            status = EXCLUDED.status,
            created_at = NOW()
        """,
        (collection, org_id, embedding_dim, embedding_model, index_name, status),
    )


def _index_exists(conn: Any, index_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM pg_indexes WHERE indexname = %s",
        (index_name,),
    ).fetchone()
    return row is not None


def _validate_slice_dimension(
    conn: Any,
    *,
    table: str,
    collection: str,
    org_id: str,
    embedding_dim: int,
) -> None:
    safe_table = validate_sql_identifier(table, label="pgvector table name")
    row = conn.execute(
        f"""
        SELECT COUNT(*)
        FROM {safe_table}
        WHERE collection = %s AND org_id = %s AND embedding IS NOT NULL
          AND COALESCE(embedding_dim, vector_dims(embedding)) <> %s
        """,
        (collection, org_id, embedding_dim),
    ).fetchone()
    bad = int(row[0]) if row else 0
    if bad > 0:
        raise ValueError(
            f"Cannot create HNSW index for collection={collection!r} org_id={org_id!r}: "
            f"{bad} row(s) have a different embedding dimension than {embedding_dim}. "
            "Run a clean reindex before switching embedding models."
        )


def ensure_hnsw_index(
    conn: Any,
    *,
    table: str,
    collection: str,
    org_id: str,
    embedding_dim: int,
    embedding_model: str = "",
) -> str | None:
    """Create partial HNSW index for one tenant slice if missing (idempotent)."""
    table = validate_sql_identifier(table, label="pgvector table name")
    coll = (collection or "").strip()
    oid = require_non_empty_org_id(org_id, operation="ensure_hnsw_index")
    dim = int(embedding_dim)
    if not coll or dim <= 0:
        return None
    index_name = index_name_for(coll, oid, dim)
    if _index_exists(conn, index_name):
        _upsert_registry_row(
            conn,
            collection=coll,
            org_id=oid,
            embedding_dim=dim,
            embedding_model=embedding_model,
            index_name=index_name,
            status=_STATUS_READY,
        )
        return index_name
    _validate_slice_dimension(
        conn,
        table=table,
        collection=coll,
        org_id=oid,
        embedding_dim=dim,
    )
    _upsert_registry_row(
        conn,
        collection=coll,
        org_id=oid,
        embedding_dim=dim,
        embedding_model=embedding_model,
        index_name=index_name,
        status=_STATUS_BUILDING,
    )
    statement = sql.SQL(
        """
        CREATE INDEX IF NOT EXISTS {index_name}
            ON {table}
            USING hnsw ((embedding::vector({embedding_dim})) vector_cosine_ops)
            WITH (m = 16, ef_construction = 64)
            WHERE collection = {collection}
              AND org_id = {org_id}
              AND embedding_dim = {embedding_dim}
        """
    ).format(
        index_name=sql.Identifier(index_name),
        table=sql.Identifier(table),
        collection=sql.Literal(coll),
        org_id=sql.Literal(oid),
        embedding_dim=sql.Literal(dim),
    )
    conn.execute(statement)
    _upsert_registry_row(
        conn,
        collection=coll,
        org_id=oid,
        embedding_dim=dim,
        embedding_model=embedding_model,
        index_name=index_name,
        status=_STATUS_READY,
    )
    log.info(
        "[pgvector_hnsw] index ready name=%s collection=%s org_id=%s dim=%d",
        index_name,
        coll,
        oid,
        dim,
    )
    return index_name


def _drop_hnsw_indexes_on_conn(
    conn: Any,
    *,
    table: str,
    collection: str,
    org_id: str,
) -> list[str]:
    """Drop all registered HNSW indexes for a collection+org slice (model change / clean rebuild)."""
    coll = (collection or "").strip()
    oid = require_non_empty_org_id(org_id, operation="drop_hnsw_indexes_for_slice")
    dropped: list[str] = []
    index_names: list[str] = []
    if _registry_table_exists(conn):
        rows = conn.execute(
            """
            SELECT index_name
            FROM kb_vector_indexes
            WHERE collection = %s AND org_id = %s
            """,
            (coll, oid),
        ).fetchall()
        index_names = [str(row[0]) for row in rows if row and row[0]]
        conn.execute(
            """
            UPDATE kb_vector_indexes
            SET status = %s
            WHERE collection = %s AND org_id = %s
            """,
            (_STATUS_STALE, coll, oid),
        )
    if not index_names:
        dim_rows = conn.execute(
            f"""
            SELECT DISTINCT embedding_dim
            FROM {table}
            WHERE collection = %s AND org_id = %s AND embedding_dim IS NOT NULL
            """,
            (coll, oid),
        ).fetchall()
        index_names = [
            index_name_for(coll, oid, int(row[0]))
            for row in dim_rows
            if row and row[0] is not None
        ]
    for name in index_names:
        conn.execute(sql.SQL("DROP INDEX IF EXISTS {index_name}").format(
            index_name=sql.Identifier(name),
        ))
        dropped.append(name)
    if dropped:
        log.info(
            "[pgvector_hnsw] dropped indexes collection=%s org_id=%s count=%d",
            coll,
            oid,
            len(dropped),
        )
    return dropped


def list_hnsw_status(
    conn: Any,
    *,
    collection: str | None = None,
    org_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Return registry rows for environment probes and admin tooling."""
    if not _registry_table_exists(conn):
        return []
    clauses = ["status = %s"]
    params: list[Any] = [_STATUS_READY]
    if collection:
        clauses.append("collection = %s")
        params.append(collection.strip())
    if org_id:
        clauses.append("org_id = %s")
        params.append(org_id.strip())
    params.append(max(1, min(limit, 500)))
    where_sql = " AND ".join(clauses)
    rows = conn.execute(
        f"""
        SELECT collection, org_id, embedding_dim, embedding_model, index_name, status
        FROM kb_vector_indexes
        WHERE {where_sql}
        ORDER BY created_at DESC
        LIMIT %s
        """,
        params,
    ).fetchall()
    return [
        {
            "collection": str(row[0]),
            "org_id": str(row[1]),
            "embedding_dim": int(row[2]),
            "embedding_model": str(row[3] or ""),
            "index_name": str(row[4]),
            "status": str(row[5]),
        }
        for row in rows
    ]


def list_slices_missing_hnsw(conn: Any, *, table: str, limit: int = 20) -> list[dict[str, Any]]:
    """Distinct kb_chunks slices that have rows but no READY registry entry."""
    if not _registry_table_exists(conn):
        return []
    rows = conn.execute(
        f"""
        SELECT c.collection, c.org_id, c.embedding_dim, COUNT(*) AS row_count
        FROM {table} c
        LEFT JOIN kb_vector_indexes i
          ON i.collection = c.collection
         AND i.org_id = c.org_id
         AND i.embedding_dim = c.embedding_dim
         AND i.status = %s
        WHERE c.embedding IS NOT NULL
          AND c.embedding_dim IS NOT NULL
          AND i.index_name IS NULL
        GROUP BY c.collection, c.org_id, c.embedding_dim
        ORDER BY row_count DESC
        LIMIT %s
        """,
        (_STATUS_READY, max(1, min(limit, 100))),
    ).fetchall()
    return [
        {
            "collection": str(row[0]),
            "org_id": str(row[1]),
            "embedding_dim": int(row[2]),
            "row_count": int(row[3]),
        }
        for row in rows
    ]


def ensure_hnsw_index_for_slice(
    *,
    table: str,
    collection: str,
    org_id: str,
    embedding_dim: int,
    embedding_model: str = "",
) -> str | None:
    """Ensure partial HNSW index using an admin/bypass connection for DDL."""
    from local_rag.db.pgvector_pool import get_pgvector_connection

    with get_pgvector_connection(bypass_rls=True) as conn:
        index_name = ensure_hnsw_index(
            conn,
            table=table,
            collection=collection,
            org_id=org_id,
            embedding_dim=embedding_dim,
            embedding_model=embedding_model,
        )
        conn.commit()
    return index_name


def drop_hnsw_indexes_for_slice(
    *,
    table: str,
    collection: str,
    org_id: str,
) -> list[str]:
    """Drop partial HNSW indexes for a tenant slice using bypass RLS for DDL."""
    from local_rag.db.pgvector_pool import get_pgvector_connection

    with get_pgvector_connection(bypass_rls=True) as conn:
        dropped = _drop_hnsw_indexes_on_conn(
            conn,
            table=table,
            collection=collection,
            org_id=org_id,
        )
        conn.commit()
    return dropped
