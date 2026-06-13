"""Startup warnings for model catalog configuration."""

from __future__ import annotations

from local_rag.logger import log

_LOG_FMT = "[catalog] %s"


def log_catalog_startup_warnings() -> None:
    try:
        from local_rag.db.model_catalog_store import is_model_catalog_enabled
    except ImportError:
        return
    if not is_model_catalog_enabled():
        return
    _warn_legacy_org_sidecar_keys()
    _warn_missing_generation_catalog_rows()


def _warn_legacy_org_sidecar_keys() -> None:
    try:
        from local_rag.org.env_secrets import COHERE_API_KEY_ENV, JINA_API_KEY_ENV, read_org_env
        from local_rag.workspace.loader import workspace_root
    except ImportError:
        return
    orgs_root = workspace_root() / "orgs"
    if not orgs_root.is_dir():
        return
    for org_dir in orgs_root.iterdir():
        if not org_dir.is_dir():
            continue
        env = read_org_env(org_dir.name)
        if env.get(JINA_API_KEY_ENV) or env.get(COHERE_API_KEY_ENV):
            log.warning(
                _LOG_FMT,
                (
                    f"Org {org_dir.name!r} has legacy Jina/Cohere keys in orgs/{org_dir.name}/.env; "
                    "connect models via Platform → Organization defaults → Cloud inference models."
                ),
            )


def _warn_missing_generation_catalog_rows() -> None:
    from local_rag.db.model_catalog_store import get_catalog_row_by_repo_id
    from local_rag.db.model_catalog_types import ModelClass
    from local_rag.generation.config import generation_from_manifest
    from local_rag.project.loader import list_projects, load_manifest

    for project_id in list_projects():
        if project_id.startswith("_"):
            continue
        manifest = load_manifest(project_id)
        if manifest is None:
            continue
        cfg = generation_from_manifest(manifest.to_dict())
        if not cfg.enabled or not cfg.model:
            continue
        row = get_catalog_row_by_repo_id(
            cfg.model,
            model_class=ModelClass.ONLINE_LLM,
            active_only=True,
            org_id=None,
        )
        if row is None:
            log.warning(
                _LOG_FMT,
                (
                    f"Project {project_id!r} generation.model={cfg.model!r} "
                    "has no active platform catalog row."
                ),
            )
