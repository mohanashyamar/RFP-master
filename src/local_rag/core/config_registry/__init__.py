"""Single authoritative config field registry."""

from __future__ import annotations

from local_rag.core.config_registry.ingest_fields import INGEST_FIELDS
from local_rag.core.config_registry.legacy_fields import LEGACY_FIELDS
from local_rag.core.config_registry.model_fields import MODEL_FIELDS
from local_rag.core.config_registry.platform_fields import PLATFORM_FIELDS
from local_rag.core.config_registry.retrieval_fields import RETRIEVAL_FIELDS
from local_rag.core.config_registry.security_fields import SECURITY_FIELDS
from local_rag.core.config_registry.storage_fields import STORAGE_FIELDS
from local_rag.core.config_registry.types import ConfigFieldSpec, ConfigTier

ALL_CONFIG_FIELDS: tuple[ConfigFieldSpec, ...] = (
    *PLATFORM_FIELDS,
    *STORAGE_FIELDS,
    *MODEL_FIELDS,
    *RETRIEVAL_FIELDS,
    *INGEST_FIELDS,
    *SECURITY_FIELDS,
    *LEGACY_FIELDS,
)

_FIELDS_BY_KEY: dict[str, ConfigFieldSpec] = {spec.env_key: spec for spec in ALL_CONFIG_FIELDS}

if len(_FIELDS_BY_KEY) != len(ALL_CONFIG_FIELDS):
    raise RuntimeError("duplicate env_key in config registry")

RUNTIME_CONFIG_KEYS: frozenset[str] = frozenset(
    spec.env_key for spec in ALL_CONFIG_FIELDS if spec.runtime_config
)

ALLOWED_CONFIG_KEYS: frozenset[str] = frozenset(
    spec.env_key for spec in ALL_CONFIG_FIELDS if spec.api_put_allowed
)

SETTINGS_SAVE_KEYS: frozenset[str] = frozenset(
    spec.env_key for spec in ALL_CONFIG_FIELDS if spec.settings_save
)

RESTART_REQUIRED_KEYS: frozenset[str] = frozenset(
    spec.env_key for spec in ALL_CONFIG_FIELDS if spec.requires_restart
)

LIVE_APPLY_SAFE_KEYS: frozenset[str] = frozenset(
    spec.env_key
    for spec in ALL_CONFIG_FIELDS
    if spec.api_put_allowed and not spec.requires_restart
)

SECRET_ENV_KEYS: frozenset[str] = frozenset(
    spec.env_key for spec in ALL_CONFIG_FIELDS if spec.secret
)

PROD_ENV_KEYS: frozenset[str] = frozenset(
    spec.env_key
    for spec in ALL_CONFIG_FIELDS
    if spec.tier in (ConfigTier.PLATFORM, ConfigTier.SECRET)
)

MANIFEST_ALWAYS_EMITS_KEYS: frozenset[str] = frozenset(
    spec.env_key for spec in ALL_CONFIG_FIELDS if spec.manifest_always_emits
)

MANIFEST_ENV_MAPPINGS: dict[str, str] = {
    spec.env_key: spec.manifest_path
    for spec in ALL_CONFIG_FIELDS
    if spec.manifest_path
}

EXTRA_RUNTIME_KEYS: frozenset[str] = frozenset({
    "PROJECT_ROOT",
    "HF_OFFLINE",
    "LOG_DIR",
    "VECTOR_DB_PATH",
    "KNOWLEDGE_BASE_PATH",
    "INGEST_EXCEL_MARKDOWN_MODE",
    "INGEST_EXCEL_FLATTEN_MERGES",
    "INGEST_ANCHOR_COLUMN",
    "INGEST_ANCHOR_COLUMN_INDEX",
    "INGEST_QUARANTINE_SUSPICIOUS",
    "INGEST_PARENT_CHILD_ROLLUP",
    "INGEST_PARENT_TEXT_MAX_CHARS",
    "INGEST_PDF_TABLE_MODE",
    "INGEST_CORPUS_TAGS",
    "INGEST_ENRICH_METADATA",
    "LOCAL_RAG_MANAGER_CACHE_MAX",
    "CHROMA_TENANT",
    "CHROMA_DATABASE",
    "BM25_PATH",
    "BM25_STORAGE_BACKEND",
    "BM25_BUCKET_NAME",
    "BM25_PREFIX",
})

RUNTIME_STRING_KEYS: frozenset[str] = frozenset(ALLOWED_CONFIG_KEYS) | EXTRA_RUNTIME_KEYS

REGISTRY_BUILTIN_DEFAULTS: dict[str, str] = {
    spec.env_key: spec.default for spec in ALL_CONFIG_FIELDS if spec.default != ""
}

EXTRA_DEFAULTS: dict[str, str] = {
    "HF_OFFLINE": "false",
    "LOG_DIR": "logs",
    "VECTOR_DB_PATH": "vector_db",
    "KNOWLEDGE_BASE_PATH": "knowledge_base",
    "INGEST_EXCEL_MARKDOWN_MODE": "tabular",
    "INGEST_EXCEL_FLATTEN_MERGES": "true",
    "INGEST_ANCHOR_COLUMN": "",
    "INGEST_ANCHOR_COLUMN_INDEX": "0",
    "INGEST_QUARANTINE_SUSPICIOUS": "false",
    "INGEST_PARENT_CHILD_ROLLUP": "true",
    "INGEST_PARENT_TEXT_MAX_CHARS": "8000",
    "INGEST_PDF_TABLE_MODE": "auto",
    "INGEST_CORPUS_TAGS": "",
    "CHROMA_TENANT": "",
    "CHROMA_DATABASE": "",
    "BM25_PATH": "",
    "INGEST_ENRICH_METADATA": "false",
    "LOCAL_RAG_MANAGER_CACHE_MAX": "3",
}


def get_field_spec(env_key: str) -> ConfigFieldSpec | None:
    return _FIELDS_BY_KEY.get(env_key)


def manifest_env_from_registry(manifest: object) -> dict[str, str]:
    """Map manifest to env keys (delegates to project loader implementation)."""
    from local_rag.project.loader import manifest_to_env_updates

    return manifest_to_env_updates(manifest)


__all__ = [
    "ALL_CONFIG_FIELDS",
    "ALLOWED_CONFIG_KEYS",
    "ConfigFieldSpec",
    "ConfigTier",
    "EXTRA_DEFAULTS",
    "EXTRA_RUNTIME_KEYS",
    "LIVE_APPLY_SAFE_KEYS",
    "MANIFEST_ALWAYS_EMITS_KEYS",
    "MANIFEST_ENV_MAPPINGS",
    "PROD_ENV_KEYS",
    "REGISTRY_BUILTIN_DEFAULTS",
    "RESTART_REQUIRED_KEYS",
    "RUNTIME_CONFIG_KEYS",
    "RUNTIME_STRING_KEYS",
    "SECRET_ENV_KEYS",
    "SETTINGS_SAVE_KEYS",
    "get_field_spec",
    "manifest_env_from_registry",
]
