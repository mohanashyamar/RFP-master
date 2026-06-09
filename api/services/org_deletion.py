"""Admin organization soft-delete orchestration."""

from __future__ import annotations

import threading
from typing import Any

from local_rag.db.organization_store import ensure_organization, soft_delete_organization
from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.logger import log
from local_rag.workspace.loader import load_workspace


def _purge_org_vector_data(org_id: str) -> None:
    try:
        from local_rag.vectorstore.chroma_client import purge_org_chroma

        deleted = purge_org_chroma(org_id)
        log.info(
            "organization vector purge finished org_id=%s collections=%d",
            org_id,
            len(deleted),
        )
    except Exception as exc:
        log.error("organization vector purge failed org_id=%s error=%s", org_id, exc)


def schedule_org_vector_data_deletion(org_id: str) -> None:
    threading.Thread(
        target=_purge_org_vector_data,
        args=(org_id,),
        name=f"org-vector-purge-{org_id}",
        daemon=True,
    ).start()


def admin_soft_delete_organization(org_id: str) -> dict[str, Any]:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for admin organization soft-delete.")
    manifest = load_workspace()
    record = manifest.organization_by_id(org_id)
    if record is None:
        raise ValueError(f"Organization not found: {org_id}")
    ensure_organization(org_id, record.display_name)
    from api.services.org_runtime import get_org_registry_service
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import revoke_api_keys_for_org

    registry = get_org_registry_service()
    if registry.is_org_running(org_id):
        registry.stop_org(org_id)
    revoked = revoke_api_keys_for_org(org_id)
    if not soft_delete_organization(org_id):
        from local_rag.db.organization_store import get_organization

        existing = get_organization(org_id)
        if existing is not None and not existing.is_active:
            raise ValueError(f"Organization already inactive: {org_id}")
        raise ValueError(f"Organization not found in registry: {org_id}")
    invalidate_api_key_cache()
    schedule_org_vector_data_deletion(org_id)
    log.info("organization soft-deleted org_id=%s revoked_keys=%d", org_id, revoked)
    return {"org_id": org_id, "status": "inactive", "revoked_keys": revoked}
