"""Storage and index config fields."""

from __future__ import annotations

from local_rag.core.config_registry.types import ConfigFieldSpec, ConfigTier

_STORAGE_MANIFEST_ALWAYS = True

STORAGE_FIELDS: tuple[ConfigFieldSpec, ...] = (
    ConfigFieldSpec(
        env_key="VECTOR_DB_PATH",
        tier=ConfigTier.MANIFEST,
        default="vector_db",
        rag_attr="storage.vector_db_path",
        manifest_path="index.path",
        manifest_always_emits=_STORAGE_MANIFEST_ALWAYS,
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="KNOWLEDGE_BASE_PATH",
        tier=ConfigTier.MANIFEST,
        default="knowledge_base",
        rag_attr="storage.knowledge_base_path",
        manifest_path="index.knowledge_base_path",
        manifest_always_emits=_STORAGE_MANIFEST_ALWAYS,
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="COLLECTION_NAME",
        tier=ConfigTier.MANIFEST,
        default="smartd_kb",
        rag_attr="storage.collection_name",
        manifest_path="index.collection",
        manifest_always_emits=_STORAGE_MANIFEST_ALWAYS,
        settings_save=True,
        api_put_allowed=True,
        live_apply_safe=False,
        requires_restart=True,
    ),
    ConfigFieldSpec(
        env_key="CHROMA_TENANT",
        tier=ConfigTier.MANIFEST,
        default="",
        manifest_path="index.tenant",
        manifest_always_emits=_STORAGE_MANIFEST_ALWAYS,
        api_put_allowed=True,
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="CHROMA_DATABASE",
        tier=ConfigTier.MANIFEST,
        default="",
        manifest_path="index.database",
        manifest_always_emits=_STORAGE_MANIFEST_ALWAYS,
        api_put_allowed=True,
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="BM25_PATH",
        tier=ConfigTier.MANIFEST,
        default="",
        manifest_path="index.bm25_path",
        manifest_always_emits=_STORAGE_MANIFEST_ALWAYS,
        api_put_allowed=True,
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="BM25_STORAGE_BACKEND",
        tier=ConfigTier.PLATFORM,
        default="local",
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="BM25_BUCKET_NAME",
        tier=ConfigTier.PLATFORM,
        default="",
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="BM25_PREFIX",
        tier=ConfigTier.PLATFORM,
        default="bm25/",
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="SMARTD_DB_ENCRYPTION_KEY",
        tier=ConfigTier.SECRET,
        default="",
        rag_attr="storage.db_encryption_key",
        secret=True,
        api_put_allowed=True,
        env_merge=True,
    ),
)
