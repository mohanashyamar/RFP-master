"""Org-scoped vector database catalog operations."""

from __future__ import annotations

from typing import Any

from local_rag.db.vector_db_catalog_store import (
    delete_vector_db_row,
    get_active_vector_db,
    get_vector_db_row_by_id,
    insert_vector_db_row,
    insert_vector_db_row_from_vendor,
    list_vector_db_rows,
    update_vector_db_credentials,
)
from local_rag.db.vector_db_catalog_types import (
    VectorDbCatalogError,
    VectorDbCatalogRow,
    VectorDbHosting,
    VectorDbStatus,
    VectorDbType,
)


def provision_vendor_db(
    *,
    db_type: str,
    display_name: str,
    endpoint: str | None = None,
    port: int | None = None,
    api_key_plain: str | None = None,
    connection_string_plain: str | None = None,
    collection_name: str | None = None,
    extra_config: dict[str, Any] | None = None,
    is_default: bool = False,
) -> VectorDbCatalogRow:
    return insert_vector_db_row(
        db_type=db_type,
        hosting=VectorDbHosting.VENDOR.value,
        org_id=None,
        display_name=display_name,
        endpoint=endpoint,
        port=port,
        api_key_plain=api_key_plain,
        connection_string_plain=connection_string_plain,
        collection_name=collection_name,
        extra_config=extra_config,
        is_default=is_default,
        status=VectorDbStatus.PENDING,
    )


def connect_org_to_vendor_db(org_id: str, vendor_catalog_id: str) -> VectorDbCatalogRow:
    oid = (org_id or "").strip()
    if not oid:
        raise VectorDbCatalogError("org_id is required.")
    vendor = get_vector_db_row_by_id(vendor_catalog_id)
    if vendor is None or vendor.org_id is not None:
        raise VectorDbCatalogError("Vendor vector DB instance not found.")
    if vendor.status != VectorDbStatus.ACTIVE:
        raise VectorDbCatalogError("Vendor vector DB instance is not active.")
    existing = get_active_vector_db(oid)
    if existing is not None and existing.org_id == oid:
        return existing
    return insert_vector_db_row_from_vendor(org_id=oid, vendor=vendor)


def provision_org_byod(
    org_id: str,
    *,
    db_type: str,
    display_name: str,
    endpoint: str | None = None,
    port: int | None = None,
    api_key_plain: str | None = None,
    connection_string_plain: str | None = None,
    collection_name: str | None = None,
    extra_config: dict[str, Any] | None = None,
) -> VectorDbCatalogRow:
    oid = (org_id or "").strip()
    if not oid:
        raise VectorDbCatalogError("org_id is required.")
    return insert_vector_db_row(
        db_type=db_type,
        hosting=VectorDbHosting.BYOD.value,
        org_id=oid,
        display_name=display_name,
        endpoint=endpoint,
        port=port,
        api_key_plain=api_key_plain,
        connection_string_plain=connection_string_plain,
        collection_name=collection_name,
        extra_config=extra_config,
        is_default=True,
        status=VectorDbStatus.PENDING,
    )


def disconnect_org_db(org_id: str, catalog_id: str) -> bool:
    oid = (org_id or "").strip()
    row = get_vector_db_row_by_id(catalog_id)
    if row is None or row.org_id != oid:
        return False
    return delete_vector_db_row(catalog_id)


def update_org_db_credentials(
    org_id: str,
    catalog_id: str,
    *,
    api_key_plain: str | None = None,
    connection_string_plain: str | None = None,
    endpoint: str | None = None,
    port: int | None = None,
    collection_name: str | None = None,
    extra_config: dict[str, Any] | None = None,
) -> VectorDbCatalogRow:
    oid = (org_id or "").strip()
    row = get_vector_db_row_by_id(catalog_id)
    if row is None or row.org_id != oid:
        raise VectorDbCatalogError("Organization vector DB row not found.")
    updated = update_vector_db_credentials(
        catalog_id,
        api_key_plain=api_key_plain,
        connection_string_plain=connection_string_plain,
        endpoint=endpoint,
        port=port,
        collection_name=collection_name,
        extra_config=extra_config,
    )
    if updated is None:
        raise VectorDbCatalogError("Failed to update organization vector DB credentials.")
    return updated


def list_org_vector_dbs(org_id: str) -> list[VectorDbCatalogRow]:
    oid = (org_id or "").strip()
    if not oid:
        return []
    return list_vector_db_rows(org_id=oid, status=VectorDbStatus.ACTIVE)


def list_vendor_vector_dbs() -> list[VectorDbCatalogRow]:
    return list_vector_db_rows(vendor_only=True, status=VectorDbStatus.ACTIVE)


def list_connectable_vendor_dbs() -> list[VectorDbCatalogRow]:
    return list_vendor_vector_dbs()
