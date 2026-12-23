"""Business logic for the vector database catalog API."""

from __future__ import annotations

from typing import Any

from local_rag.db.pgvector_pool import reset_pgvector_pool_for_catalog
from local_rag.db.vector_db_catalog_bootstrap import bootstrap_pgvector_for_catalog_row
from local_rag.db.vector_db_catalog_org import (
    connect_org_to_vendor_db,
    disconnect_org_db,
    list_connectable_vendor_dbs,
    list_org_vector_dbs,
    list_vendor_vector_dbs,
    provision_org_byod,
    provision_vendor_db,
    update_org_db_credentials,
)
from local_rag.db.vector_db_catalog_store import (
    delete_vector_db_row,
    get_active_vector_db,
    get_vector_db_row_by_id,
    is_vector_db_catalog_enabled,
    set_vector_db_status,
)
from local_rag.db.vector_db_catalog_types import (
    VectorDbCatalogError,
    VectorDbCatalogRow,
    VectorDbStatus,
    VectorDbType,
)
from local_rag.logger import log


def _finalize_catalog_row(row: VectorDbCatalogRow) -> VectorDbCatalogRow:
    try:
        if row.db_type == VectorDbType.PGVECTOR:
            bootstrap_pgvector_for_catalog_row(row)
            reset_pgvector_pool_for_catalog(row.id)
        activated = set_vector_db_status(row.id, VectorDbStatus.ACTIVE)
        if activated is None:
            raise VectorDbCatalogError("Vector DB catalog row not found.")
        return activated
    except Exception:
        log.exception("vector catalog bootstrap failed catalog_id=%s", row.id)
        set_vector_db_status(
            row.id,
            VectorDbStatus.FAILED,
            error_message="vector database bootstrap failed",
        )
        raise


def admin_row_payload(row: VectorDbCatalogRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "org_id": row.org_id,
        "db_type": row.db_type.value,
        "hosting": row.hosting.value,
        "status": row.status.value,
        "display_name": row.display_name,
        "endpoint": row.endpoint,
        "port": row.port,
        "collection_name": row.collection_name,
        "extra_config": dict(row.extra_config),
        "is_default": row.is_default,
        "error_message": row.error_message,
        "has_api_key": bool((row.api_key_enc or "").strip()),
        "has_connection_string": bool((row.connection_string_enc or "").strip()),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "activated_at": row.activated_at.isoformat() if row.activated_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def org_row_payload(row: VectorDbCatalogRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "db_type": row.db_type.value,
        "hosting": row.hosting.value,
        "status": row.status.value,
        "display_name": row.display_name,
        "endpoint": row.endpoint,
        "port": row.port,
        "collection_name": row.collection_name,
        "extra_config": dict(row.extra_config),
        "is_default": row.is_default,
        "connected": True,
    }


def list_vendor_dbs() -> list[dict[str, Any]]:
    return [admin_row_payload(row) for row in list_vendor_vector_dbs()]


def provision_vendor_db_entry(
    *,
    db_type: str,
    display_name: str,
    endpoint: str | None = None,
    port: int | None = None,
    api_key: str | None = None,
    connection_string: str | None = None,
    collection_name: str | None = None,
    extra_config: dict[str, Any] | None = None,
    is_default: bool = False,
) -> dict[str, Any]:
    row = provision_vendor_db(
        db_type=db_type,
        display_name=display_name,
        endpoint=endpoint,
        port=port,
        api_key_plain=api_key,
        connection_string_plain=connection_string,
        collection_name=collection_name,
        extra_config=extra_config,
        is_default=is_default,
    )
    row = _finalize_catalog_row(row)
    return admin_row_payload(row)


def activate_vendor_db(catalog_id: str) -> dict[str, Any]:
    row = get_vector_db_row_by_id(catalog_id)
    if row is None or row.org_id is not None:
        raise VectorDbCatalogError("Vector DB catalog row not found.")
    row = _finalize_catalog_row(row)
    return admin_row_payload(row)


def deactivate_vendor_db(catalog_id: str) -> dict[str, Any]:
    row = set_vector_db_status(catalog_id, VectorDbStatus.DEACTIVATED)
    if row is None:
        raise VectorDbCatalogError("Vector DB catalog row not found.")
    return admin_row_payload(row)


def remove_vendor_db(catalog_id: str) -> bool:
    row = get_vector_db_row_by_id(catalog_id)
    if row is None or row.org_id is not None:
        return False
    reset_pgvector_pool_for_catalog(catalog_id)
    return delete_vector_db_row(catalog_id)


def list_org_dbs(org_id: str) -> dict[str, list[dict[str, Any]]]:
    connected_rows = list_org_vector_dbs(org_id)
    connected_types = {row.db_type.value for row in connected_rows}
    connectable: list[dict[str, Any]] = []
    for row in list_connectable_vendor_dbs():
        payload = org_row_payload(row)
        payload["connected"] = row.db_type.value in connected_types
        connectable.append(payload)
    connected = [org_row_payload(row) for row in connected_rows]
    return {"connectable": connectable, "connected": connected}


def connect_org_to_vendor(org_id: str, vendor_catalog_id: str) -> dict[str, Any]:
    row = connect_org_to_vendor_db(org_id, vendor_catalog_id)
    row = _finalize_catalog_row(row)
    return org_row_payload(row)


def provision_org_byod_entry(
    org_id: str,
    *,
    db_type: str,
    display_name: str,
    endpoint: str | None = None,
    port: int | None = None,
    api_key: str | None = None,
    connection_string: str | None = None,
    collection_name: str | None = None,
    extra_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row = provision_org_byod(
        org_id,
        db_type=db_type,
        display_name=display_name,
        endpoint=endpoint,
        port=port,
        api_key_plain=api_key,
        connection_string_plain=connection_string,
        collection_name=collection_name,
        extra_config=extra_config,
    )
    row = _finalize_catalog_row(row)
    return org_row_payload(row)


def update_org_credentials_entry(
    org_id: str,
    catalog_id: str,
    *,
    api_key: str | None = None,
    connection_string: str | None = None,
    endpoint: str | None = None,
    port: int | None = None,
    collection_name: str | None = None,
    extra_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row = update_org_db_credentials(
        org_id,
        catalog_id,
        api_key_plain=api_key,
        connection_string_plain=connection_string,
        endpoint=endpoint,
        port=port,
        collection_name=collection_name,
        extra_config=extra_config,
    )
    if connection_string and row.db_type == VectorDbType.PGVECTOR:
        row = _finalize_catalog_row(row)
    else:
        reset_pgvector_pool_for_catalog(catalog_id)
    return org_row_payload(row)


def disconnect_org_db_entry(org_id: str, catalog_id: str) -> bool:
    reset_pgvector_pool_for_catalog(catalog_id)
    return disconnect_org_db(org_id, catalog_id)


def get_active_db_for_org(org_id: str) -> VectorDbCatalogRow | None:
    return get_active_vector_db(org_id)


def sync_org_backend_with_catalog(org_id: str, backend: str) -> None:
    """Ensure org catalog default matches activated backend after migration."""
    if not is_vector_db_catalog_enabled():
        return
    oid = (org_id or "").strip()
    target = (backend or "").strip().lower()
    if not oid or target not in {item.value for item in VectorDbType}:
        return
    active = get_active_vector_db(oid)
    if active is not None and active.db_type.value == target:
        return
    vendor_rows = [row for row in list_vendor_vector_dbs() if row.db_type.value == target]
    if not vendor_rows:
        log.info(
            "[vector_db_catalog] no vendor row for backend=%s org_id=%s — skip catalog sync",
            target,
            oid,
        )
        return
    vendor = vendor_rows[0]
    try:
        connect_org_to_vendor_db(oid, vendor.id)
    except VectorDbCatalogError as exc:
        log.warning("[vector_db_catalog] sync failed org_id=%s backend=%s error=%s", oid, target, exc)
