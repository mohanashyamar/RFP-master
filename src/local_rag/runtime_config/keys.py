"""Configuration key categories for layering and apply behavior."""

from __future__ import annotations

# Deployment / secrets — safe in root .env for IT; never returned in full to UI consumers.
INFRA_AND_SECRET_KEYS: frozenset[str] = frozenset({
    "HF_OFFLINE",
    "LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL", "LLM_MAX_OUTPUT_TOKENS",
    "JINA_API_KEY",
    "COHERE_API_KEY",
    "EMBEDDING_INFERENCE_PROVIDER", "RERANKER_INFERENCE_PROVIDER",
    "SMARTD_DB_ENCRYPTION_KEY",
    "MCP_REQUIRE_LOCAL_INFERENCE", "MCP_LOG_REDACT",
    "RETRIEVAL_AUDIT_ENABLED",
    "INGEST_QUARANTINE_SUSPICIOUS",
})

# Written to repo root .env on project apply (pointers + secrets), not full tuning surface.
ROOT_ENV_ON_APPLY_KEYS: frozenset[str] = frozenset({
    *INFRA_AND_SECRET_KEYS,
})
