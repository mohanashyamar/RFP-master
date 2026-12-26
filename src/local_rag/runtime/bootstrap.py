"""Single entry for merging env/manifest into runtime config."""

from __future__ import annotations

import os
from pathlib import Path
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from local_rag.core.rag_config import RAGConfig

_BOOTSTRAP_LOG_FMT = "[bootstrap] %s"


def bootstrap_runtime(*, apply_active_project: bool = True) -> dict[str, str]:
    """
    Merge defaults → profile → env → manifest and sync ``local_rag.config``.

    Call from API/MCP/CLI startup — not at ``import local_rag.config``.
    """
    _load_dotenv_for_startup()
    from local_rag.runtime.project_store_policy import validate_cloud_project_store

    validate_cloud_project_store()
    from local_rag.runtime.security_flags import freeze_runtime_security_flags

    freeze_runtime_security_flags()
    import local_rag.config as config_mod

    values: dict[str, str]
    if apply_active_project:
        from local_rag.project.bootstrap import apply_active_project_to_runtime
        from local_rag.runtime_config.resolver import get_runtime_config, reload_runtime_config

        if apply_active_project_to_runtime() is not None:
            values = get_runtime_config()
        else:
            values = reload_runtime_config()
    else:
        from local_rag.runtime_config.resolver import reload_runtime_config

        values = reload_runtime_config()
    config_mod._RUNTIME_BOOTSTRAPPED = True  # noqa: SLF001
    from local_rag.core.active_context import clear_active_context, set_active_context
    from local_rag.core.context_builder import RAGContextBuilder
    try:
        set_active_context(RAGContextBuilder.from_env())
    except Exception:
        clear_active_context()
        from local_rag.logger import log

        log.exception("[bootstrap] Failed to build the active RAG context")
        raise
    from local_rag.db_crypto import validate_encryption_key_at_startup

    validate_encryption_key_at_startup()
    from local_rag.ingest.limits_env import enforce_ingest_limit_configuration, log_ingest_limit_warnings

    enforce_ingest_limit_configuration()
    log_ingest_limit_warnings()
    _log_vector_storage_warnings()
    from local_rag.db.catalog_startup_warnings import log_catalog_startup_warnings

    log_catalog_startup_warnings()
    return values


def _load_dotenv_for_startup() -> None:
    from dotenv import find_dotenv, load_dotenv

    dotenv_path = find_dotenv(usecwd=True)
    if not dotenv_path:
        return
    raw_profile = os.getenv("CONFIG_PROFILE", "").strip().lower()
    profile = raw_profile or "dev"
    allow_in_prod = os.getenv("SMARTD_ALLOW_DOTENV_IN_PROD", "").strip().lower() in {"1", "true", "yes"}
    is_production_profile = profile in {"prod", "production", "staging"}
    if is_production_profile and not allow_in_prod:
        raise RuntimeError(
            f"Refusing to load .env at startup for CONFIG_PROFILE={profile!r}. "
            "Set SMARTD_ALLOW_DOTENV_IN_PROD=true only for explicit break-glass debugging."
        )
    load_dotenv(dotenv_path=Path(dotenv_path), override=False)


def load_project_dotenv(project_id: str) -> Path | None:
    """Load ``projects/<id>/.env`` without overriding host or root ``.env`` values."""
    from dotenv import load_dotenv

    from local_rag.project.loader import ENV_FILENAME, project_dir

    env_path = project_dir(project_id) / ENV_FILENAME
    if not env_path.is_file():
        return None
    load_dotenv(dotenv_path=env_path, override=False)
    return env_path


def snapshot_org_env(org_id: str) -> dict[str, str]:
    """Read org ``.env`` values for spawn-based worker propagation (no host mutation)."""
    from dotenv import dotenv_values

    from local_rag.org.env_secrets import org_env_path

    oid = (org_id or "").strip()
    if not oid:
        return {}
    env_path = org_env_path(oid)
    if not env_path.is_file():
        return {}
    raw = dotenv_values(env_path)
    return {str(key): str(value) for key, value in raw.items() if key and value is not None}


@contextmanager
def scoped_org_dotenv(org_id: str) -> Iterator[Path | None]:
    """Temporarily apply orgs/<org_id>/.env to os.environ and restore on exit."""
    from dotenv import dotenv_values

    from local_rag.org.env_secrets import org_env_path

    oid = (org_id or "").strip()
    if not oid:
        yield None
        return
    env_path = org_env_path(oid)
    if not env_path.is_file():
        yield None
        return
    raw = dotenv_values(env_path)
    added_keys: list[str] = []
    for key, value in raw.items():
        if not key or value is None:
            continue
        if key not in os.environ:
            os.environ[str(key)] = str(value)
            added_keys.append(str(key))
    try:
        yield env_path
    finally:
        for key in added_keys:
            os.environ.pop(key, None)


def load_org_dotenv(org_id: str) -> Path | None:
    """Load ``orgs/<org_id>/.env`` without overriding host or root ``.env`` values."""
    from dotenv import load_dotenv

    from local_rag.org.env_secrets import org_env_path

    oid = (org_id or "").strip()
    if not oid:
        return None
    env_path = org_env_path(oid)
    if not env_path.is_file():
        return None
    load_dotenv(dotenv_path=env_path, override=False)
    return env_path


def _log_vector_storage_warnings() -> None:
    from local_rag.logger import log
    from local_rag.org.context import get_active_org_id
    from local_rag.org.vector_storage import vector_storage_report, warn_mixed_org_storage
    from local_rag.project.context import get_active_project_id

    org_id = get_active_org_id()
    if org_id:
        for message in warn_mixed_org_storage(org_id):
            log.warning(_BOOTSTRAP_LOG_FMT, message)
    project_id = get_active_project_id()
    if project_id:
        report = vector_storage_report(project_id, org_id=org_id)
        should_warn = report.mode == "unlinked" or (
            report.legacy_path_exists and report.recommendation != "ok"
        )
        if should_warn:
            log.warning(_BOOTSTRAP_LOG_FMT, report.recommendation)


def bootstrap_runtime_config(*, apply_active_project: bool = True) -> RAGConfig:
    """Bootstrap and return frozen ``RAGConfig`` when core is available."""
    bootstrap_runtime(apply_active_project=apply_active_project)
    from local_rag.core.config_builder import get_active_rag_config
    return get_active_rag_config()
