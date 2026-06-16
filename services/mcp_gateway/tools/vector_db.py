"""MCP tools for organization vector database catalog."""

from __future__ import annotations

import json
import threading
from typing import Any

from api.services import vector_db_catalog_service as vdb_svc
from local_rag.db.vector_db_catalog_store import is_vector_db_catalog_enabled
from services.mcp_gateway.tools._common import (
    ensure_ready,
    format_json,
    mcp_audit,
    parse_json_object,
    require_mcp_admin_org,
    require_mcp_reader_org,
)


def _require_catalog() -> str | None:
    if not is_vector_db_catalog_enabled():
        return "[ERROR] Vector DB catalog requires PROJECT_STORE=postgres and DATABASE_URL."
    return None


def _optional_extra_config(extra_config_json: str) -> tuple[dict[str, Any] | None, str | None]:
    if not (extra_config_json or "").strip():
        return None, None
    return parse_json_object(extra_config_json, "extra_config_json")


def _list_org_vector_dbs_impl(startup_done: threading.Event, org_id: str = "") -> str:
    oid, err = require_mcp_reader_org(startup_done, org_id)
    if err:
        return err
    if msg := _require_catalog():
        return msg
    try:
        payload = vdb_svc.list_org_dbs(oid)
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_list_org_vector_dbs", oid)
    return format_json(payload)


def _connect_org_vector_db_impl(
    startup_done: threading.Event,
    org_id: str = "",
    vendor_catalog_id: str = "",
) -> str:
    oid, err = require_mcp_admin_org(startup_done, org_id)
    if err:
        return err
    if msg := _require_catalog():
        return msg
    catalog_id = (vendor_catalog_id or "").strip()
    if not catalog_id:
        return "[ERROR] vendor_catalog_id is required"
    try:
        payload = vdb_svc.connect_org_to_vendor(oid, catalog_id)
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_connect_org_vector_db", oid, catalog_id=catalog_id)
    return format_json(payload)


def _validated_byod_db_type(db_type: str) -> str | None:
    value = (db_type or "").strip().lower()
    if value in {"pgvector", "chroma", "qdrant"}:
        return value
    return None


def _provision_byod_vector_db_impl(
    startup_done: threading.Event,
    org_id: str = "",
    db_type: str = "",
    display_name: str = "",
    endpoint: str = "",
    port: int = 0,
    api_key: str = "",
    connection_string: str = "",
    collection_name: str = "",
    extra_config_json: str = "",
) -> str:
    oid, err = require_mcp_admin_org(startup_done, org_id)
    if err:
        return err
    if msg := _require_catalog():
        return msg
    db_type_value = _validated_byod_db_type(db_type)
    if db_type_value is None:
        return "[ERROR] db_type must be pgvector, chroma, or qdrant"
    if not (display_name or "").strip():
        return "[ERROR] display_name is required"
    extra_config, err = _optional_extra_config(extra_config_json)
    if err:
        return err
    try:
        payload = vdb_svc.provision_org_byod_entry(
            oid,
            db_type=db_type_value,
            display_name=display_name.strip(),
            endpoint=endpoint or None,
            port=port if port > 0 else None,
            api_key=api_key or None,
            connection_string=connection_string or None,
            collection_name=collection_name or None,
            extra_config=extra_config,
        )
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_provision_byod_vector_db", oid, db_type=db_type_value)
    return format_json(payload)


def _rotate_vector_db_credentials_impl(
    startup_done: threading.Event,
    org_id: str = "",
    catalog_id: str = "",
    api_key: str = "",
    connection_string: str = "",
    endpoint: str = "",
    port: int = 0,
    collection_name: str = "",
    extra_config_json: str = "",
) -> str:
    oid, err = require_mcp_admin_org(startup_done, org_id)
    if err:
        return err
    if msg := _require_catalog():
        return msg
    cid = (catalog_id or "").strip()
    if not cid:
        return "[ERROR] catalog_id is required"
    extra_config, err = _optional_extra_config(extra_config_json)
    if err:
        return err
    try:
        payload = vdb_svc.update_org_credentials_entry(
            oid,
            cid,
            api_key=api_key or None,
            connection_string=connection_string or None,
            endpoint=endpoint or None,
            port=port if port > 0 else None,
            collection_name=collection_name or None,
            extra_config=extra_config,
        )
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_rotate_vector_db_credentials", oid, catalog_id=cid)
    return format_json(payload)


def _disconnect_org_vector_db_impl(
    startup_done: threading.Event,
    org_id: str = "",
    catalog_id: str = "",
) -> str:
    oid, err = require_mcp_admin_org(startup_done, org_id)
    if err:
        return err
    if msg := _require_catalog():
        return msg
    cid = (catalog_id or "").strip()
    if not cid:
        return "[ERROR] catalog_id is required"
    try:
        removed = vdb_svc.disconnect_org_db_entry(oid, cid)
    except Exception as exc:
        return f"[ERROR] {exc}"
    if not removed:
        return "[ERROR] Organization vector DB not found."
    mcp_audit("mcp_disconnect_org_vector_db", oid, catalog_id=cid)
    return format_json({"deleted": True, "id": cid})


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def list_org_vector_dbs(org_id: str = "") -> str:
        """List vector DB connections for an organization."""
        return _list_org_vector_dbs_impl(startup_done, org_id)

    @mcp.tool()
    def connect_org_vector_db(org_id: str = "", vendor_catalog_id: str = "") -> str:
        """Connect organization to a platform vendor vector DB catalog entry."""
        return _connect_org_vector_db_impl(startup_done, org_id, vendor_catalog_id)

    @mcp.tool()
    def provision_byod_vector_db(
        org_id: str = "",
        db_type: str = "",
        display_name: str = "",
        endpoint: str = "",
        port: int = 0,
        api_key: str = "",
        connection_string: str = "",
        collection_name: str = "",
        extra_config_json: str = "",
    ) -> str:
        """Provision a bring-your-own vector database for an organization."""
        return _provision_byod_vector_db_impl(
            startup_done,
            org_id,
            db_type,
            display_name,
            endpoint,
            port,
            api_key,
            connection_string,
            collection_name,
            extra_config_json,
        )

    @mcp.tool()
    def rotate_vector_db_credentials(
        org_id: str = "",
        catalog_id: str = "",
        api_key: str = "",
        connection_string: str = "",
        endpoint: str = "",
        port: int = 0,
        collection_name: str = "",
        extra_config_json: str = "",
    ) -> str:
        """Update credentials for an org vector DB connection."""
        return _rotate_vector_db_credentials_impl(
            startup_done,
            org_id,
            catalog_id,
            api_key,
            connection_string,
            endpoint,
            port,
            collection_name,
            extra_config_json,
        )

    @mcp.tool()
    def disconnect_org_vector_db(org_id: str = "", catalog_id: str = "") -> str:
        """Disconnect an organization from a vector DB catalog entry."""
        return _disconnect_org_vector_db_impl(startup_done, org_id, catalog_id)
