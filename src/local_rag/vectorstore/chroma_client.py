"""Chroma client factory — PersistentClient (local) or HttpClient (RaaS)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings

DEFAULT_CHROMA_TENANT = "default_tenant"
DEFAULT_CHROMA_DATABASE = "default_database"


def chroma_http_enabled() -> bool:
    return bool(os.getenv("CHROMA_HOST", "").strip())


def _chroma_connection_settings() -> Settings:
    host = os.getenv("CHROMA_HOST", "").strip() or "localhost"
    port_raw = os.getenv("CHROMA_PORT", "8000").strip()
    try:
        port = int(port_raw)
    except ValueError:
        port = 8000
    ssl = os.getenv("CHROMA_SSL", "").strip().lower() in {"1", "true", "yes"}
    return Settings(
        chroma_api_impl="chromadb.api.fastapi.FastAPI",
        chroma_server_host=host,
        chroma_server_http_port=port,
        chroma_server_ssl_enabled=ssl,
    )


def chroma_server_heartbeat() -> None:
    """Ping Chroma HTTP heartbeat without a tenant-scoped client (safe after server reset)."""
    import httpx

    settings = _chroma_connection_settings()
    scheme = "https" if settings.chroma_server_ssl_enabled else "http"
    url = (
        f"{scheme}://{settings.chroma_server_host}:"
        f"{settings.chroma_server_http_port}/api/v2/heartbeat"
    )
    response = httpx.get(url, timeout=5.0)
    response.raise_for_status()


def open_chroma_for_index(
    *,
    path: str | Path | None = None,
    tenant: str | None = None,
    database: str | None = None,
) -> Any:
    """
    Open a Chroma client for a project/org index block.

    HTTP/RaaS: requires ``tenant`` and ``database`` (``path`` ignored).
    Local: uses ``path`` (PersistentClient directory).
    """
    path_str = str(path.resolve()) if isinstance(path, Path) else path
    if chroma_http_enabled():
        if not tenant or not database:
            raise ValueError(
                "Chroma HTTP mode requires tenant and database on the index block.",
            )
        return create_chroma_client(tenant=tenant, database=database)
    return create_chroma_client(path=path_str)


def create_chroma_client(
    *,
    path: str | None = None,
    tenant: str | None = None,
    database: str | None = None,
) -> Any:
    """
    Return a Chroma client for the active deployment mode.

    When CHROMA_HOST is set, uses HttpClient with tenant/database (RaaS).
    Org tenants are auto-provisioned when missing (idempotent; survives Chroma resets).
    Otherwise uses PersistentClient at ``path`` (local dev; isolation via path).
    """
    if chroma_http_enabled():
        resolved_tenant = tenant or DEFAULT_CHROMA_TENANT
        resolved_database = database or DEFAULT_CHROMA_DATABASE
        if resolved_tenant != DEFAULT_CHROMA_TENANT:
            provision_org_chroma(resolved_tenant, database_name=database)
        settings = _chroma_connection_settings()
        return chromadb.HttpClient(
            host=settings.chroma_server_host,
            port=settings.chroma_server_http_port,
            ssl=settings.chroma_server_ssl_enabled,
            tenant=resolved_tenant,
            database=resolved_database,
        )
    if not path:
        from local_rag import config

        path = str(config.active_vector_db_path())
    return chromadb.PersistentClient(path=path)


def _admin_client() -> Any:
    return chromadb.AdminClient(settings=_chroma_connection_settings())


def provision_org_chroma(org_id: str, database_name: str | None = None) -> None:
    """Create Chroma tenant and database for an organisation (HTTP mode only; idempotent)."""
    if not chroma_http_enabled():
        return
    from local_rag.logger import log
    from local_rag.org.storage import org_database, org_tenant, validate_org_id_segment

    validate_org_id_segment(org_id)
    tenant = org_tenant(org_id)
    db = org_database(org_id, database_name)
    admin = _admin_client()
    try:
        admin.get_tenant(name=tenant)
    except Exception:
        try:
            admin.create_tenant(name=tenant)
            log.info("[chroma] created tenant %r", tenant)
        except Exception as exc:
            log.warning("[chroma] create_tenant %r: %s", tenant, exc)
    try:
        admin.get_database(name=db, tenant=tenant)
    except Exception:
        try:
            admin.create_database(name=db, tenant=tenant)
            log.info("[chroma] created database %r for tenant %r", db, tenant)
        except Exception as exc:
            log.warning("[chroma] create_database %r@%r: %s", db, tenant, exc)


def ensure_org_chroma(org_id: str, database_name: str | None = None) -> None:
    """Alias for idempotent org provisioning after Chroma reset or first HTTP use."""
    provision_org_chroma(org_id, database_name=database_name)


def ensure_workspace_orgs_chroma() -> list[str]:
    """
    Provision Chroma tenant/database for every organisation in workspace.yaml.

    Call at API startup (HTTP/RaaS) so a wiped Chroma server matches workspace metadata.
    """
    if not chroma_http_enabled():
        return []
    from local_rag.workspace.org import list_organizations

    ensured: list[str] = []
    for org in list_organizations():
        provision_org_chroma(org.id)
        ensured.append(org.id)
    return ensured


def purge_org_chroma(org_id: str) -> list[str]:
    """Delete all Chroma collections for an organisation (HTTP mode only)."""
    if not chroma_http_enabled():
        return []
    from local_rag.logger import log
    from local_rag.org.storage import org_database, org_tenant, validate_org_id_segment

    validate_org_id_segment(org_id)
    tenant = org_tenant(org_id)
    database = org_database(org_id)
    client = create_chroma_client(tenant=tenant, database=database)
    deleted: list[str] = []
    try:
        collections = client.list_collections()
    except Exception as exc:
        log.warning("[chroma] list_collections for %r@%r: %s", tenant, database, exc)
        return deleted
    for coll in collections:
        name = coll.name if hasattr(coll, "name") else str(coll)
        try:
            client.delete_collection(name)
            deleted.append(name)
        except Exception as exc:
            log.warning("[chroma] delete_collection %r: %s", name, exc)
    if deleted:
        log.info("[chroma] purged %d collection(s) for org %r", len(deleted), org_id)
    return deleted


def deprovision_org_chroma(org_id: str) -> None:
    """Remove org Chroma collections; tenant deletion is not supported by Chroma."""
    purge_org_chroma(org_id)
