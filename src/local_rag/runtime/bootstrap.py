"""Single entry for merging env/manifest into runtime config."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from local_rag.core.rag_config import RAGConfig


def bootstrap_runtime(*, apply_active_project: bool = True) -> dict[str, str]:
    """
    Merge defaults → profile → env → manifest and sync ``local_rag.config``.

    Call from API/MCP/CLI startup — not at ``import local_rag.config``.
    """
    import local_rag.config as config_mod

    if apply_active_project:
        from local_rag.project.bootstrap import apply_active_project_to_runtime
        apply_active_project_to_runtime()
    from local_rag.runtime_config.resolver import reload_runtime_config
    values = reload_runtime_config()
    config_mod._RUNTIME_BOOTSTRAPPED = True  # noqa: SLF001
    from local_rag.core.config_builder import refresh_active_rag_config
    refresh_active_rag_config()
    from local_rag.core.active_context import clear_active_context, set_active_context
    from local_rag.core.context_builder import RAGContextBuilder
    try:
        set_active_context(RAGContextBuilder.from_env())
    except Exception:
        clear_active_context()
    from local_rag.db_crypto import validate_encryption_key_at_startup

    validate_encryption_key_at_startup()
    return values


def bootstrap_runtime_config(*, apply_active_project: bool = True) -> RAGConfig:
    """Bootstrap and return frozen ``RAGConfig`` when core is available."""
    bootstrap_runtime(apply_active_project=apply_active_project)
    from local_rag.core.config_builder import get_active_rag_config
    return get_active_rag_config()
