"""Async Postgres accessors for the global model catalog."""

from __future__ import annotations

from typing import Any

from local_rag.db.model_catalog_store import (
    _CATALOG_SELECT,
    _fetch_catalog_rows,
    _row_from_record,
    is_model_catalog_enabled,
)
from local_rag.db.model_catalog_types import ModelCatalogRow, ModelClass, ModelStatus
from local_rag.db.postgres_async import ensure_schema_async, get_async_postgres_connection


async def list_catalog_rows_async(
    *,
    status: ModelStatus | None = None,
    model_class: ModelClass | None = None,
) -> list[ModelCatalogRow]:
    if not is_model_catalog_enabled():
        return []
    clauses: list[str] = []
    params: list[Any] = []
    if status is not None:
        clauses.append("status = %s")
        params.append(status.value)
    if model_class is not None:
        clauses.append("model_class = %s")
        params.append(model_class.value)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    async def _fetch(conn: Any) -> list[ModelCatalogRow]:
        await ensure_schema_async()
        query = f"{_CATALOG_SELECT} {where_sql} ORDER BY display_name ASC".strip()
        cur = await conn.execute(query, tuple(params))
        rows = await cur.fetchall()
        return [_row_from_record(row) for row in rows]

    async with get_async_postgres_connection(bypass_rls=True) as conn:
        return await _fetch(conn)


async def get_catalog_row_by_id_async(model_id: str) -> ModelCatalogRow | None:
    if not is_model_catalog_enabled() or not model_id:
        return None

    async def _fetch(conn: Any) -> ModelCatalogRow | None:
        await ensure_schema_async()
        query = f"{_CATALOG_SELECT} WHERE id = %s".strip()
        cur = await conn.execute(query, (model_id,))
        rows = await cur.fetchall()
        if not rows:
            return None
        return _row_from_record(rows[0])

    async with get_async_postgres_connection(bypass_rls=True) as conn:
        return await _fetch(conn)
