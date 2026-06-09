"""Legacy env alias fields (parse-only, not API/UI writable)."""

from __future__ import annotations

from local_rag.core.config_registry.types import ConfigFieldSpec, ConfigTier

LEGACY_FIELDS: tuple[ConfigFieldSpec, ...] = (
    ConfigFieldSpec(
        env_key="RETRIEVAL_ENABLE_RESCUE",
        tier=ConfigTier.LEGACY,
        default="",
        legacy_of="RESCUE_MODE",
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="RETRIEVAL_LOG_NO_MATCH_CANDIDATES",
        tier=ConfigTier.LEGACY,
        default="",
        legacy_of="NO_MATCH_FORENSICS_MODE",
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="QUERY_ROUTING_ENABLED",
        tier=ConfigTier.LEGACY,
        default="",
        legacy_of="QUERY_ROUTING_MODE",
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="MULTI_HOP_ENABLED",
        tier=ConfigTier.LEGACY,
        default="",
        legacy_of="MULTI_HOP_MODE",
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="QUERY_CACHE_ENABLED",
        tier=ConfigTier.LEGACY,
        default="",
        legacy_of="QUERY_CACHE_MODE",
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="GROUNDING_CHECK_ENABLED",
        tier=ConfigTier.LEGACY,
        default="",
        legacy_of="GROUNDING_CHECK_MODE",
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="RETRIEVAL_AUDIT_ENABLED",
        tier=ConfigTier.LEGACY,
        default="",
        legacy_of="RETRIEVAL_AUDIT_MODE",
        api_put_allowed=True,
        env_merge=True,
    ),
    ConfigFieldSpec(
        env_key="INGEST_QUEUE_ENABLED",
        tier=ConfigTier.LEGACY,
        default="",
        legacy_of="INGEST_QUEUE_MODE",
        env_merge=True,
    ),
)
