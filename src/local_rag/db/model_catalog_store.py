"""Postgres-backed global model catalog (vendor-provisioned, org read-only at API layer)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Sequence

from local_rag.db.model_catalog_paths import compute_local_dir, model_class_for_catalog_role
from local_rag.db.model_catalog_types import (
    CatalogRowInsert,
    ModelCatalogError,
    ModelCatalogRow,
    ModelClass,
    ModelNotFoundError,
    ModelNotReadyError,
    ModelStatus,
    row_to_model_spec_dict,
)
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text
from local_rag.logger import log

_SQL_STATUS_EQ = "status = %s"


def is_model_catalog_enabled() -> bool:
    if not is_postgres_store_enabled():
        return False
    try:
        import psycopg_pool  # noqa: F401
    except ImportError:
        return False
    return True


def _json_list(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(str(item) for item in value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return ()
        if isinstance(parsed, list):
            return tuple(str(item) for item in parsed)
    return ()


def _enum_value(raw: Any, enum_cls: type) -> Any:
    if raw is None:
        raise ModelCatalogError("Missing enum value in catalog row.")
    return enum_cls(str(raw))


def _row_optional_str(record: Sequence[Any], index: int) -> str | None:
    return str(record[index]) if record[index] is not None else None


def _row_optional_int(record: Sequence[Any], index: int) -> int | None:
    return int(record[index]) if record[index] is not None else None


def _row_optional_float(record: Sequence[Any], index: int) -> float | None:
    return float(record[index]) if record[index] is not None else None


def _row_from_record(record: Sequence[Any]) -> ModelCatalogRow:
    return ModelCatalogRow(
        id=str(record[0]),
        org_id=_row_optional_str(record, 1),
        repo_id=str(record[2]),
        display_name=str(record[3]),
        model_class=_enum_value(record[4], ModelClass),
        status=_enum_value(record[5], ModelStatus),
        download_pct=int(record[6] or 0),
        error_message=_row_optional_str(record, 7),
        local_dir=_row_optional_str(record, 8),
        base_url=_row_optional_str(record, 9),
        api_key_enc=_row_optional_str(record, 10),
        provider_tag=_row_optional_str(record, 11),
        embedding_dim=_row_optional_int(record, 12),
        max_tokens=_row_optional_int(record, 13),
        query_style=_row_optional_str(record, 14),
        embedding_family=_row_optional_str(record, 15),
        tags=_json_list(record[16]),
        hf_downloads=_row_optional_int(record, 17),
        hf_likes=_row_optional_int(record, 18),
        cloud_inference_provider=_row_optional_str(record, 19),
        cloud_model_id=_row_optional_str(record, 20),
        compatible_rerankers=_json_list(record[21]),
        endpoint=_row_optional_str(record, 22),
        recommended_chunk_tokens=_row_optional_int(record, 23),
        recommended_overlap_tokens=_row_optional_int(record, 24),
        rerank_passage_tokens=_row_optional_int(record, 25),
        min_recommended_ram_gb=_row_optional_float(record, 26),
        block_on_insufficient_hardware=bool(record[27]),
        tier=str(record[28] or "curated"),
        provider=str(record[29] or "local"),
        role=str(record[30] or "embedding"),
        created_at=record[31],
        activated_at=record[32],
        updated_at=record[33],
    )


_CATALOG_SELECT = """
SELECT
    id, org_id, repo_id, display_name, model_class, status, download_pct, error_message,
    local_dir, base_url, api_key_enc, provider_tag, embedding_dim, max_tokens,
    query_style, embedding_family, tags, hf_downloads, hf_likes,
    cloud_inference_provider, cloud_model_id, compatible_rerankers, endpoint,
    recommended_chunk_tokens, recommended_overlap_tokens, rerank_passage_tokens,
    min_recommended_ram_gb, block_on_insufficient_hardware,
    tier, provider, role, created_at, activated_at, updated_at
FROM model_catalog
"""


def _vendor_scope_clause(vendor_only: bool) -> tuple[str, tuple[Any, ...]]:
    if vendor_only:
        return "org_id IS NULL", ()
    return "", ()


def _org_scope_clause(org_id: str | None) -> tuple[str, tuple[Any, ...]]:
    oid = (org_id or "").strip()
    if not oid:
        return "org_id IS NULL", ()
    return "org_id = %s", (oid,)


def _fetch_catalog_rows(
    conn: Any,
    *,
    where_sql: str = "",
    params: tuple[Any, ...] = (),
    order_sql: str = "ORDER BY display_name ASC",
) -> list[ModelCatalogRow]:
    query = f"{_CATALOG_SELECT} {where_sql} {order_sql}".strip()
    rows = conn.execute(query, params).fetchall()
    return [_row_from_record(row) for row in rows]


def _model_catalog_table_exists(conn: Any) -> bool:
    row = conn.execute("SELECT to_regclass('public.model_catalog') IS NOT NULL AS ok").fetchone()
    return bool(row and row[0])


def list_catalog_rows(
    *,
    status: ModelStatus | None = None,
    model_class: ModelClass | None = None,
    org_id: str | None = None,
    vendor_only: bool = False,
) -> list[ModelCatalogRow]:
    if not is_model_catalog_enabled():
        return []
    clauses: list[str] = []
    params: list[Any] = []
    if vendor_only or org_id is None:
        scope_sql, scope_params = _vendor_scope_clause(vendor_only or org_id is None)
        if scope_sql:
            clauses.append(scope_sql)
            params.extend(scope_params)
    else:
        scope_sql, scope_params = _org_scope_clause(org_id)
        if scope_sql:
            clauses.append(scope_sql)
            params.extend(scope_params)
    if status is not None:
        clauses.append(_SQL_STATUS_EQ)
        params.append(status.value)
    if model_class is not None:
        clauses.append("model_class = %s")
        params.append(model_class.value)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        if not _model_catalog_table_exists(conn):
            return []
        return _fetch_catalog_rows(conn, where_sql=where_sql, params=tuple(params))


def list_active_models(
    *,
    model_class: ModelClass | None = None,
    org_id: str | None = None,
    vendor_only: bool = True,
) -> list[ModelCatalogRow]:
    return list_catalog_rows(
        status=ModelStatus.ACTIVE,
        model_class=model_class,
        org_id=org_id,
        vendor_only=vendor_only if org_id is None else False,
    )


def get_catalog_row_by_id(model_id: str) -> ModelCatalogRow | None:
    if not is_model_catalog_enabled() or not model_id:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        if not _model_catalog_table_exists(conn):
            return None
        rows = _fetch_catalog_rows(conn, where_sql="WHERE id = %s", params=(model_id,))
    return rows[0] if rows else None


def get_catalog_row_by_repo_id(
    repo_id: str,
    *,
    model_class: ModelClass | None = None,
    active_only: bool = False,
    org_id: str | None = None,
) -> ModelCatalogRow | None:
    if not is_model_catalog_enabled() or not repo_id:
        return None
    oid = (org_id or "").strip()
    if oid:
        org_row = _get_scoped_catalog_row_by_repo_id(
            repo_id,
            model_class=model_class,
            active_only=active_only,
            org_id=oid,
        )
        if org_row is not None:
            return org_row
    return _get_scoped_catalog_row_by_repo_id(
        repo_id,
        model_class=model_class,
        active_only=active_only,
        org_id=None,
    )


def _get_scoped_catalog_row_by_repo_id(
    repo_id: str,
    *,
    model_class: ModelClass | None,
    active_only: bool,
    org_id: str | None,
) -> ModelCatalogRow | None:
    clauses = ["repo_id = %s"]
    params: list[Any] = [repo_id]
    scope_sql, scope_params = _org_scope_clause(org_id)
    if scope_sql:
        clauses.append(scope_sql)
        params.extend(scope_params)
    if model_class is not None:
        clauses.append("model_class = %s")
        params.append(model_class.value)
    if active_only:
        clauses.append(_SQL_STATUS_EQ)
        params.append(ModelStatus.ACTIVE.value)
    where_sql = f"WHERE {' AND '.join(clauses)}"
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        if not _model_catalog_table_exists(conn):
            return None
        rows = _fetch_catalog_rows(conn, where_sql=where_sql, params=tuple(params))
    return rows[0] if rows else None


def get_org_catalog_row_by_repo_id(
    org_id: str,
    repo_id: str,
    *,
    model_class: ModelClass | None = None,
    active_only: bool = False,
) -> ModelCatalogRow | None:
    oid = (org_id or "").strip()
    if not oid:
        return None
    return _get_scoped_catalog_row_by_repo_id(
        repo_id,
        model_class=model_class,
        active_only=active_only,
        org_id=oid,
    )


def get_active_model(
    model_class: ModelClass,
    *,
    repo_id: str | None = None,
) -> ModelCatalogRow:
    if repo_id:
        row = get_catalog_row_by_repo_id(repo_id, model_class=model_class, active_only=True)
        if row is None:
            raise ModelNotFoundError(f"No active catalog row for {repo_id!r} ({model_class.value}).")
        return row
    rows = list_active_models(model_class=model_class)
    if not rows:
        raise ModelNotReadyError(f"No active {model_class.value} model in catalog.")
    return max(rows, key=lambda item: item.activated_at or item.created_at or datetime.min)


def decrypt_catalog_api_key(row: ModelCatalogRow) -> str:
    stored = (row.api_key_enc or "").strip()
    if not stored:
        return ""
    return decrypt_text(stored)


def insert_catalog_row(fields: CatalogRowInsert) -> ModelCatalogRow:
    if not is_model_catalog_enabled():
        raise ModelCatalogError("Model catalog requires PROJECT_STORE=postgres and DATABASE_URL.")
    model_id = str(uuid.uuid4())
    resolved_local_dir = fields.local_dir
    if (
        resolved_local_dir is None
        and fields.model_class in {
            ModelClass.OFFLINE_EMBEDDING,
            ModelClass.OFFLINE_RERANKING,
            ModelClass.OFFLINE_LLM,
        }
        and not fields.cloud_inference_provider
    ):
        resolved_local_dir = compute_local_dir(fields.model_class, fields.repo_id)
    api_key_enc = encrypt_text(fields.api_key_plain) if fields.api_key_plain else None
    now = datetime.now(timezone.utc)
    activated_at = now if fields.status == ModelStatus.ACTIVE else None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO model_catalog (
                id, org_id, repo_id, display_name, model_class, status, download_pct,
                local_dir, base_url, api_key_enc, provider_tag,
                embedding_dim, max_tokens, query_style, embedding_family, tags,
                cloud_inference_provider, cloud_model_id, compatible_rerankers,
                endpoint, recommended_chunk_tokens, recommended_overlap_tokens,
                rerank_passage_tokens, min_recommended_ram_gb,
                block_on_insufficient_hardware, tier, provider, role,
                activated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s, %s::jsonb,
                %s, %s, %s::jsonb,
                %s, %s, %s,
                %s, %s,
                %s, %s, %s, %s,
                %s
            )
            """,
            (
                model_id,
                fields.org_id,
                fields.repo_id,
                fields.display_name,
                fields.model_class.value,
                fields.status.value,
                fields.download_pct,
                resolved_local_dir,
                fields.base_url,
                api_key_enc,
                fields.provider_tag,
                fields.embedding_dim,
                fields.max_tokens,
                fields.query_style,
                fields.embedding_family,
                json.dumps(list(fields.tags or [])),
                fields.cloud_inference_provider,
                fields.cloud_model_id,
                json.dumps(list(fields.compatible_rerankers or [])),
                fields.endpoint,
                fields.recommended_chunk_tokens,
                fields.recommended_overlap_tokens,
                fields.rerank_passage_tokens,
                fields.min_recommended_ram_gb,
                fields.block_on_insufficient_hardware,
                fields.tier,
                fields.provider,
                fields.role,
                activated_at,
            ),
        )
        conn.commit()
    row = get_catalog_row_by_id(model_id)
    if row is None:
        raise ModelCatalogError("Failed to read catalog row after insert.")
    log.info(
        "Model catalog row created id=%s repo_id=%s class=%s status=%s",
        model_id,
        fields.repo_id,
        fields.model_class.value,
        fields.status.value,
    )
    return row


def update_download_progress(model_id: str, download_pct: int) -> None:
    if not is_model_catalog_enabled():
        return
    pct = max(0, min(int(download_pct), 100))
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE model_catalog
            SET download_pct = %s, updated_at = now()
            WHERE id = %s
            """,
            (pct, model_id),
        )
        conn.commit()


def set_catalog_status(
    model_id: str,
    status: ModelStatus,
    *,
    error_message: str | None = None,
    download_pct: int | None = None,
) -> ModelCatalogRow | None:
    if not is_model_catalog_enabled():
        return None
    set_parts = [_SQL_STATUS_EQ, "error_message = %s", "updated_at = now()"]
    params: list[Any] = [status.value, error_message]
    if download_pct is not None:
        set_parts.append("download_pct = %s")
        params.append(max(0, min(int(download_pct), 100)))
    if status == ModelStatus.ACTIVE:
        set_parts.append("activated_at = now()")
    params.append(model_id)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            f"UPDATE model_catalog SET {', '.join(set_parts)} WHERE id = %s",
            tuple(params),
        )
        conn.commit()
    return get_catalog_row_by_id(model_id)


def repo_id_registered(
    repo_id: str,
    model_class: ModelClass,
    *,
    org_id: str | None = None,
) -> bool:
    return get_catalog_row_by_repo_id(repo_id, model_class=model_class, org_id=org_id) is not None


def update_catalog_api_key(model_id: str, api_key_plain: str) -> ModelCatalogRow | None:
    if not is_model_catalog_enabled() or not model_id:
        return None
    api_key_enc = encrypt_text(api_key_plain) if api_key_plain else None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE model_catalog
            SET api_key_enc = %s, updated_at = now()
            WHERE id = %s
            """,
            (api_key_enc, model_id),
        )
        conn.commit()
    return get_catalog_row_by_id(model_id)


def delete_catalog_row(model_id: str) -> bool:
    if not is_model_catalog_enabled() or not model_id:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM model_catalog WHERE id = %s", (model_id,))
        conn.commit()
        return cur.rowcount > 0


def list_status_snapshots() -> list[ModelCatalogRow]:
    if not is_model_catalog_enabled():
        return []
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        return _fetch_catalog_rows(
            conn,
            where_sql="WHERE org_id IS NULL AND status IN (%s, %s, %s)",
            params=(
                ModelStatus.DOWNLOADING.value,
                ModelStatus.PENDING.value,
                ModelStatus.FAILED.value,
            ),
            order_sql="ORDER BY updated_at DESC",
        )


def get_model_spec_dict_for_repo(repo_id: str) -> dict[str, Any] | None:
    row = get_catalog_row_by_repo_id(repo_id, active_only=True, org_id=None)
    if row is None:
        return None
    return row_to_model_spec_dict(row)


def catalog_row_from_legacy_json(entry: dict[str, Any]) -> ModelCatalogRow:
    """Build an in-memory row from legacy ``catalog.json`` (tests and seed helpers)."""
    role = str(entry.get("role") or "embedding")
    model_class = model_class_for_catalog_role(role)
    cloud_provider = entry.get("cloud_inference_provider")
    repo_id = str(entry["id"])
    local_dir: str | None = None
    if not cloud_provider or entry.get("server"):
        local_dir = compute_local_dir(model_class, repo_id)
    if cloud_provider and not entry.get("server"):
        local_dir = None
    return ModelCatalogRow(
        id=str(uuid.uuid4()),
        org_id=None,
        repo_id=repo_id,
        display_name=str(entry.get("display_name") or repo_id),
        model_class=model_class,
        status=ModelStatus.ACTIVE,
        download_pct=100,
        error_message=None,
        local_dir=local_dir,
        base_url=None,
        api_key_enc=None,
        provider_tag=None,
        embedding_dim=entry.get("dimensions"),
        max_tokens=entry.get("max_input_tokens"),
        query_style=entry.get("query_style"),
        embedding_family=entry.get("embedding_family"),
        tags=(),
        hf_downloads=None,
        hf_likes=None,
        cloud_inference_provider=cloud_provider,
        cloud_model_id=entry.get("cloud_model_id"),
        compatible_rerankers=tuple(str(x) for x in (entry.get("compatible_rerankers") or [])),
        endpoint=entry.get("endpoint"),
        recommended_chunk_tokens=entry.get("recommended_chunk_tokens"),
        recommended_overlap_tokens=entry.get("recommended_overlap_tokens"),
        rerank_passage_tokens=entry.get("rerank_passage_tokens"),
        min_recommended_ram_gb=entry.get("min_recommended_ram_gb"),
        block_on_insufficient_hardware=bool(entry.get("block_on_insufficient_hardware", False)),
        tier=str(entry.get("tier") or "curated"),
        provider=str(entry.get("provider") or "local"),
        role=role,
        created_at=None,
        activated_at=None,
        updated_at=None,
    )
