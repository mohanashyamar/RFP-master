"""Canonical organization context for ingest pipeline execution."""

from __future__ import annotations

import contextvars

from local_rag.ingest.pipeline_scope import resolve_ingest_project_id
from local_rag.org.context import get_active_org_id, set_active_org_id
from local_rag.org.isolation import OrgIsolationError, require_org_for_ingest
from local_rag.org.storage import require_project_org_id


def assert_ingest_org_context(
    project_id: str | None,
    *,
    allow_unscoped: bool = False,
) -> contextvars.Token[str | None]:
    """Validate workspace org for ``project_id`` and set active org context.

    When ``project_id`` is set, workspace YAML is authoritative. An active org
    that disagrees with the project's org raises :class:`OrgIsolationError`.
    """
    if project_id:
        canonical = require_project_org_id(project_id)
        active = get_active_org_id()
        if active and active != canonical:
            raise OrgIsolationError(
                f"Active org {active!r} does not match project {project_id!r} "
                f"org {canonical!r}",
            )
        return set_active_org_id(canonical)
    if allow_unscoped:
        org_id = require_org_for_ingest(None)
        return set_active_org_id(org_id)
    raise OrgIsolationError("project_id is required for product ingest org context")


def prepare_ingest_org_context(
    ctx: object | None,
    *,
    allow_unscoped: bool = False,
) -> contextvars.Token[str | None]:
    """Resolve ingest project and set validated active org; return reset token."""
    ingest_project_id = resolve_ingest_project_id(ctx)  # type: ignore[arg-type]
    return assert_ingest_org_context(
        ingest_project_id,
        allow_unscoped=allow_unscoped or ingest_project_id is None,
    )


def require_active_ingest_org_id() -> str:
    """Return active org after ``prepare_ingest_org_context``; raise if missing."""
    org_id = get_active_org_id()
    if not org_id:
        raise OrgIsolationError("Organization context is required.")
    return org_id
