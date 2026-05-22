"""Build RAGContext from RAGConfig."""

from __future__ import annotations

from typing import Any

from local_rag.core.context import RAGContext
from local_rag.core.rag_config import RAGConfig
from local_rag.core.config_builder import from_snapshot as config_from_snapshot
from local_rag.index.registry import get_index_backend
from local_rag.providers.factory import build_reranker
from local_rag.providers.llm.factory import build_llm_provider
from local_rag.runtime_config.state import get_active_manifest


class RAGContextBuilder:
    @staticmethod
    def config_from_snapshot(snapshot: Any) -> RAGConfig:
        return config_from_snapshot(snapshot)

    @classmethod
    def from_config(
        cls,
        config: RAGConfig,
        *,
        manifest: dict[str, Any] | None = None,
    ) -> RAGContext:
        from local_rag.plugins.discovery import load_plugins, register_builtin_plugins
        register_builtin_plugins()
        load_plugins()
        man = manifest if manifest is not None else _manifest_dict(get_active_manifest())
        index_cfg = (man or {}).get("index") if isinstance(man, dict) else None
        ctx = RAGContext(
            config=config,
            index_backend=get_index_backend(index_cfg),
            reranker=build_reranker(man, config),
            llm=build_llm_provider(config.models.llm_provider or None),
            manifest=man,
        )
        from local_rag.core.config_builder import activate_context_config
        activate_context_config(ctx)
        return ctx

    @classmethod
    def from_env(cls, *, manifest: dict[str, Any] | None = None) -> RAGContext:
        from local_rag.core.config_builder import get_active_rag_config
        return cls.from_config(get_active_rag_config(), manifest=manifest)


def _manifest_dict(manifest: Any) -> dict[str, Any] | None:
    if manifest is None:
        return None
    if hasattr(manifest, "to_dict"):
        return manifest.to_dict()
    if isinstance(manifest, dict):
        return manifest
    return None
