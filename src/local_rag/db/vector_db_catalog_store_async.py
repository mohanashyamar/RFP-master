"""Async Postgres accessors for the vector database catalog."""

from __future__ import annotations

import asyncio
from typing import Any

from local_rag.db.vector_db_catalog_store import (
    _CATALOG_SELECT,
    _row_from_record,
    is_vector_db_catalog_enabled,
)
from local_rag.db.vector_db_catalog_types import VectorDbCatalogRow, VectorDbStatus
from local_rag.db.postgres_async import ensure_schema_async, get_async_postgres_connection


async def get_vector_db_row_by_id_async(catalog_id: str) -> VectorDbCatalogRow | None:
    if not is_vector_db_catalog_enabled() or not catalog_id:
        return None

    async def _fetch(conn: Any) -> VectorDbCatalogRow | None:
        await ensure_schema_async()
        query = f"{_CATALOG_SELECT} WHERE id = %s".strip()
        cur = await conn.execute(query, (catalog_id,))
        rows = await cur.fetchall()
        if not rows:
            return None
        return _row_from_record(rows[0])

    async with get_async_postgres_connection(bypass_rls=True) as conn:
        return await _fetch(conn)


async def list_vector_db_rows_async(
    *,
    vendor_only: bool = False,
    status: VectorDbStatus | None = None,
) -> list[VectorDbCatalogRow]:
    if not is_vector_db_catalog_enabled():
        return []
    clauses: list[str] = []
    params: list[Any] = []
    if vendor_only:
        clauses.append("org_id IS NULL")
    if status is not None:
        clauses.append("status = %s")
        params.append(status.value)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    async def _fetch(conn: Any) -> list[VectorDbCatalogRow]:
        await ensure_schema_async()
        query = f"{_CATALOG_SELECT} {where_sql} ORDER BY created_at DESC".strip()
        cur = await conn.execute(query, tuple(params))
        rows = await cur.fetchall()
        return [_row_from_record(row) for row in rows]

    async with get_async_postgres_connection(bypass_rls=True) as conn:
        return await _fetch(conn)


async def run_vector_db_catalog_thread(func: Any, /, *args: Any, **kwargs: Any) -> Any:
    return await asyncio.to_thread(func, *args, **kwargs)
