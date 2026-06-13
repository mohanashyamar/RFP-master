"""Apply active KB project from disk to runtime config (API, MCP, CLI)."""

from __future__ import annotations

from local_rag.logger import log


def apply_active_project_to_runtime() -> str | None:
    """
    If ``projects/.active_project`` exists, load its manifest into the config resolver.

    Every process (API, MCP, CLI) should call this before ``RetrievalEngine`` bootstrap
    so MCP and the API use the same index as RAG Studio apply.
    """
    from local_rag.config import reload_runtime_config
    from local_rag.project.context import get_active_project_id
    from local_rag.project.loader import load_manifest
    from local_rag.runtime_config.state import request_manifest_context

    project_id = get_active_project_id()
    if not project_id:
        return None
    from local_rag.runtime.bootstrap import load_project_dotenv

    load_project_dotenv(project_id)
    manifest = load_manifest(project_id)
    if manifest is None:
        log.warning("Active project %r has no manifest; using root .env paths", project_id)
        return None
    from local_rag.compatibility.validator import validate_project

    from local_rag.project.loader import _INDEX_CONFLICT_CODES

    issues = validate_project(manifest.to_dict())
    blocking = [issue for issue in issues if issue.severity == "block"]
    hard_blocks = [i for i in blocking if i.code not in _INDEX_CONFLICT_CODES]
    if hard_blocks:
        summary = "; ".join(i.message for i in hard_blocks[:5])
        raise ValueError(f"Active project {project_id!r} manifest invalid: {summary}")
    if blocking:
        summary = "; ".join(i.message for i in blocking[:5])
        log.warning("Active project %r has stale index (%s) — re-ingest required", project_id, summary)
    from local_rag.ingest.tabular.schema_version import warn_if_tabular_index_stale

    warn_if_tabular_index_stale(project_id, manifest.to_dict())
    from local_rag.org.context import get_active_org_id
    from local_rag.org.storage import ensure_org_vector_store, resolve_vector_index_for_project
    from local_rag.workspace.org import project_ids_for_org

    org_id = get_active_org_id()
    if org_id:
        from local_rag.org.runtime import manifest_with_resolved_index

        ensure_org_vector_store(org_id)
        runtime_manifest = manifest_with_resolved_index(manifest, org_id)
        if project_id not in project_ids_for_org(org_id):
            log.warning(
                "Active project %r is not linked under organization %r in workspace.yaml. "
                "Org index path is active; link the project under the org in workspace. "
                "POST /api/workspace/structure/sync?org_id=%s",
                project_id,
                org_id,
                org_id,
            )
    else:
        data = manifest.to_dict()
        data["index"] = resolve_vector_index_for_project(project_id, manifest.index)
        from local_rag.project.manifest import ProjectManifest

        runtime_manifest = ProjectManifest.from_dict(data)
    with request_manifest_context(runtime_manifest):
        merged_values = reload_runtime_config()
        from local_rag.runtime_config.validate import validate_runtime_config

        validate_runtime_config(log_summary=True)
    from local_rag.runtime_config.resolver import adopt_global_runtime_cache

    adopt_global_runtime_cache(merged_values)
    import local_rag.config as config_mod

    log.info(
        "Active KB project %r → %s / collection %s",
        project_id,
        config_mod.active_vector_db_path(),
        config_mod.active_collection_name(),
    )
    return project_id
