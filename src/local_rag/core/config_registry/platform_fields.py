"""Platform and infra config fields."""

from __future__ import annotations

from local_rag.core.config_registry.types import ConfigFieldSpec, ConfigTier

PLATFORM_FIELDS: tuple[ConfigFieldSpec, ...] = (
    ConfigFieldSpec(
        env_key="HF_OFFLINE",
        tier=ConfigTier.PLATFORM,
        default="false",
        rag_attr="storage.hf_offline",
        env_merge=True,
        runtime_config=True,
    ),
    ConfigFieldSpec(
        env_key="LOG_DIR",
        tier=ConfigTier.PLATFORM,
        default="logs",
        rag_attr="storage.log_dir",
        env_merge=True,
        runtime_config=True,
    ),
    ConfigFieldSpec(
        env_key="PROJECT_ROOT",
        tier=ConfigTier.PLATFORM,
        default="",
        env_merge=True,
        runtime_config=False,
    ),
    ConfigFieldSpec(
        env_key="LOCAL_RAG_MANAGER_CACHE_MAX",
        tier=ConfigTier.INTERNAL,
        default="3",
        env_merge=True,
        runtime_config=False,
    ),
)
