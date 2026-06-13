"""Shared auth and structure gates for project ingest routes.

Security notes (Section 1 ingest):
- Mutation routes must use ``ProjectOrgScope`` from ``require_project_org_scope_for_member``
  and pass ``scope.org_id`` into ``require_ingest_mutation_gates`` — never rely on a
  ContextVar fallback after the dependency returns.
- Read routes use ``require_project_org_scope_for_reader`` for the same explicit binding.
- Platform-scoped API keys (``SMARTD_API_KEYS`` entry ``["*"]``) grant admin on all orgs;
  startup logs ``warn_platform_scoped_api_keys()`` when configured.
"""

from __future__ import annotations

from fastapi import HTTPException

from api.deps.structure_completeness import require_org_structure_complete
from local_rag.logger import log
from local_rag.org.storage import require_project_org_id, resolve_vector_index_for_project
from local_rag.project.loader import load_manifest
from local_rag.workspace.access import AccessDeniedError, assert_project_write_access


def require_ingest_mutation_gates(project_id: str, org_id: str) -> str:
    """Structure completeness + project write ACL for ingest mutations."""
    require_org_structure_complete(org_id)
    try:
        assert_project_write_access(project_id)
    except AccessDeniedError as exc:
        log.warning("[security] Ingest write access denied project_id=%s org_id=%s reason=%s", project_id, org_id, exc)
        from api.safe_errors import ACCESS_DENIED_DETAIL

        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc
    return org_id


def assert_wipe_org_matches_validated_org(project_id: str, validated_org_id: str) -> None:
    """Ensure workspace index binding matches the authenticated organization."""
    workspace_org = require_project_org_id(project_id)
    if workspace_org != validated_org_id:
        log.warning("[security] Ingest org mismatch project_id=%s workspace_org=%s authenticated_org=%s", project_id, workspace_org, validated_org_id)
        raise HTTPException(
            status_code=403,
            detail=(
                f"Index storage for {project_id!r} is bound to organization "
                f"{workspace_org!r}, not the authenticated organization "
                f"{validated_org_id!r}."
            ),
        )


def _normalize_index_segment(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = str(value).strip()
    return stripped or None


def assert_wipe_index_matches_org_storage(
    project_id: str,
    *,
    collection_name: str | None,
    tenant: str | None,
    database: str | None,
) -> None:
    """Ensure manifest snapshot index segments match org-resolved storage binding."""
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=f"Project {project_id!r} not found.")
    resolved = resolve_vector_index_for_project(project_id, manifest.index)
    expected = {
        "collection": _normalize_index_segment(collection_name),
        "tenant": _normalize_index_segment(tenant),
        "database": _normalize_index_segment(database),
    }
    actual = {
        "collection": _normalize_index_segment(resolved.get("collection")),
        "tenant": _normalize_index_segment(resolved.get("tenant")),
        "database": _normalize_index_segment(resolved.get("database")),
    }
    mismatches = [key for key in expected if expected[key] != actual[key]]
    if not mismatches:
        return
    details = ", ".join(
        f"{key} snapshot={expected[key]!r} storage={actual[key]!r}"
        for key in mismatches
    )
    log.warning("[security] Ingest index binding mismatch project_id=%s mismatches=%s", project_id, details)
    raise HTTPException(
        status_code=403,
        detail=(
            f"Index binding for {project_id!r} does not match organization storage "
            f"({details})."
        ),
    )
