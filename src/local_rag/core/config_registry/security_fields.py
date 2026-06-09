"""Security and MCP config fields."""

from __future__ import annotations

from local_rag.core.config_registry.types import ConfigFieldSpec, ConfigTier

SECURITY_FIELDS: tuple[ConfigFieldSpec, ...] = (
    ConfigFieldSpec(
        env_key="MCP_REQUIRE_LOCAL_INFERENCE",
        tier=ConfigTier.MANIFEST,
        default="true",
        rag_attr="security.mcp_require_local_inference",
        manifest_path="security.mcp_local_only",
        api_put_allowed=True,
        live_apply_safe=True,
    ),
    ConfigFieldSpec(
        env_key="MCP_LOG_REDACT",
        tier=ConfigTier.API_CONFIG,
        default="true",
        rag_attr="security.mcp_log_redact",
        api_put_allowed=True,
        live_apply_safe=True,
    ),
    ConfigFieldSpec(
        env_key="RETRIEVAL_AUDIT_MODE",
        tier=ConfigTier.MANIFEST,
        default="auto",
        rag_attr="security.retrieval_audit_mode",
        manifest_path="security.adaptive.retrieval_audit",
        api_put_allowed=True,
        live_apply_safe=True,
    ),
)
