"""Admin organization soft-delete orchestration."""

from __future__ import annotations

from typing import Any

from local_rag.db.organization_store import ensure_organization, soft_delete_organization
from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.logger import log
from local_rag.org.cleanup import purge_org_data_for_deletion
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.org import project_ids_for_org


def _purge_org_vector_data(org_id: str, project_ids: list[str] | None = None) -> dict[str, Any]:
    report = purge_org_data_for_deletion(
        org_id,
        project_ids=project_ids,
        revoke_keys=False,
        remove_uploads=True,
    )
    return report.to_dict()


def schedule_org_vector_data_deletion(org_id: str, project_ids: list[str] | None = None) -> dict[str, Any]:
    """Run synchronous tracked org data purge (replaces fire-and-forget daemon thread)."""
    return _purge_org_vector_data(org_id, project_ids=project_ids)


def admin_soft_delete_organization(org_id: str) -> dict[str, Any]:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for admin organization soft-delete.")
    manifest = load_workspace()
    record = manifest.organization_by_id(org_id)
    if record is None:
        raise ValueError(f"Organization not found: {org_id}")
    pids = project_ids_for_org(org_id, manifest=manifest)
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
    purge_report = purge_org_data_for_deletion(
        org_id,
        project_ids=pids,
        revoke_keys=False,
        remove_uploads=True,
    )
    log.info(
        "organization soft-deleted org_id=%s revoked_keys=%d purge_errors=%d",
        org_id,
        revoked,
        len(purge_report.errors),
    )
    return {
        "org_id": org_id,
        "status": "inactive",
        "revoked_keys": revoked,
        "purge": purge_report.to_dict(),
        "purge_errors": list(purge_report.errors),
    }
