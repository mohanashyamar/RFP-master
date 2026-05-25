"""Apply active KB project from disk to runtime config (API, MCP, CLI)."""

from __future__ import annotations

import logging

_log = logging.getLogger(__name__)


def apply_active_project_to_runtime() -> str | None:
    """
    If ``projects/.active_project`` exists, load its manifest into the config resolver.

    Every process (API, MCP, CLI) should call this before ``RetrievalEngine`` bootstrap
    so Claude and the bench use the same index as RAG Studio apply.
    """
    from local_rag.config import reload_runtime_config, set_active_manifest
    from local_rag.project.context import get_active_project_id
    from local_rag.project.loader import load_manifest

    project_id = get_active_project_id()
    if not project_id:
        return None
    manifest = load_manifest(project_id)
    if manifest is None:
        _log.warning("Active project %r has no manifest; using root .env paths", project_id)
        return None
    from local_rag.compatibility.validator import validate_project

    issues = validate_project(manifest.to_dict())
    blocking = [issue for issue in issues if issue.severity == "block"]
    if blocking:
        summary = "; ".join(issue.message for issue in blocking[:5])
        raise ValueError(f"Active project {project_id!r} manifest invalid: {summary}")
    set_active_manifest(manifest)
    reload_runtime_config()
    _log.info(
        "Active KB project %r → %s / collection %s",
        project_id,
        manifest.index.get("path"),
        manifest.index.get("collection"),
    )
    return project_id
