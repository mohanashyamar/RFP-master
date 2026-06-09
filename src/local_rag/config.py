"""
Centralized configuration for local_rag.

Values are merged by ``local_rag.runtime_config.resolver`` (defaults → profile → env → manifest)
and applied to this module via ``reload_runtime_config()``.
"""

from __future__ import annotations

from pathlib import Path
import sys
import types

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

from local_rag.runtime_config.parse import (  # noqa: E402
    parse_positive_float_env as _parse_positive_float_env,
    parse_positive_int_env as _parse_positive_int_env,
)

HF_OFFLINE: bool = False
LOG_DIR: Path = PROJECT_ROOT / "logs"
VECTOR_DB_PATH: Path = PROJECT_ROOT / "vector_db"
KNOWLEDGE_BASE_PATH: Path = PROJECT_ROOT / "knowledge_base"
COLLECTION_NAME: str = "smartd_kb"
def _initial_model_defaults() -> tuple[str, str, str]:
    from local_rag.settings_schema import BUILTIN_DEFAULTS

    return (
        BUILTIN_DEFAULTS["EMBEDDING_MODEL"],
        BUILTIN_DEFAULTS["RERANKER_MODEL"],
        BUILTIN_DEFAULTS["EMBEDDING_QUERY_FAMILY"],
    )


_EMBED, _RERANK, _QUERY_FAMILY = _initial_model_defaults()
EMBEDDING_MODEL: str = _EMBED
RERANKER_MODEL: str = _RERANK
RETRIEVAL_PRESET: str = "recommended"
EMBEDDING_QUERY_FAMILY: str = _QUERY_FAMILY
VECTOR_FETCH_PER_QUERY: int = 10
RERANK_POOL_MULTIPLIER: int = 4
RRF_K: int = 60
RRF_WEIGHT_DENSE: float = 1.0
RRF_WEIGHT_SPARSE: float = 1.0
QUERY_VARIANT_MODE: str = "smart"
QUERY_LONG_WORD_THRESHOLD: int = 12
QUERY_VARIANT_MAX: int = 6
RETRIEVAL_ENABLE_RESCUE: bool = False
RETRIEVAL_CONFIDENCE_THRESHOLD: float = 0.45
RETRIEVAL_CONFIDENCE_MARGIN: float = 0.05
RETRIEVAL_RESCUE_TOPN_MULTIPLIER: int = 2
RETRIEVAL_RESCUE_VARIANT_MODE: str = "smart"
RETRIEVAL_LOG_NO_MATCH_CANDIDATES: bool = False
RETRIEVAL_LOG_NO_MATCH_TOP_K: int = 5
RETRIEVAL_LOG_NO_MATCH_SNIPPET_CHARS: int = 200
RERANKER_MAX_CONCURRENT: int = 1
INGEST_BATCH_SIZE: int = 32
INGEST_PARSE_WORKERS: int = 2
INGEST_EXCEL_MARKDOWN_MODE: str = "tabular"
INGEST_EXCEL_FLATTEN_MERGES: bool = True
INGEST_ANCHOR_COLUMN: str | None = None
INGEST_ANCHOR_COLUMN_INDEX: int = 0
RERANK_INSTRUCTION: str = "Retrieve the most relevant passage for the given question."
SMARTD_DB_ENCRYPTION_KEY: str = ""
MCP_REQUIRE_LOCAL_INFERENCE: bool = True
RETRIEVAL_AUDIT_ENABLED: bool = False
ERASURE_AUDIT_ENABLED: bool = True
PII_RESPONSE_REDACT: bool = False
INGEST_QUARANTINE_SUSPICIOUS: bool = False
MCP_LOG_REDACT: bool = True
LLM_PROVIDER: str = ""
LLM_API_KEY: str = ""
LLM_MODEL: str = ""
LLM_BASE_URL: str = ""
LLM_MAX_OUTPUT_TOKENS: int = 8192
INGEST_CHUNK_SIZE_TOKENS: int = 1024
INGEST_CHUNK_OVERLAP_TOKENS: int = 128
INGEST_MIN_CHUNK_CHARS: int = 40
INGEST_PARENT_CHILD_ROLLUP: bool = True
INGEST_PARENT_TEXT_MAX_CHARS: int = 8000
INGEST_PDF_TABLE_MODE: str = "auto"
INGEST_ENRICH_METADATA: bool = False

# Set True only by ``local_rag.runtime.bootstrap.bootstrap_runtime()``.
_RUNTIME_BOOTSTRAPPED: bool = False


def active_vector_db_path() -> Path:
    from local_rag.runtime_config.snapshot import get_scoped_request_snapshot

    snap = get_scoped_request_snapshot()
    if snap is not None:
        return snap.active_vector_db_path(PROJECT_ROOT)
    from local_rag.core.config_builder import get_active_rag_config

    return get_active_rag_config().active_vector_db_path()


def active_collection_name() -> str:
    from local_rag.runtime_config.snapshot import get_scoped_request_snapshot

    snap = get_scoped_request_snapshot()
    if snap is not None:
        return snap.active_collection_name()
    from local_rag.core.config_builder import get_active_rag_config

    return get_active_rag_config().active_collection_name()


def active_tenant() -> str | None:
    from local_rag.runtime_config.snapshot import get_scoped_request_snapshot

    snap = get_scoped_request_snapshot()
    if snap is not None:
        return snap.active_tenant()
    from local_rag.core.config_builder import get_active_rag_config

    return get_active_rag_config().active_tenant()


def active_database() -> str | None:
    from local_rag.runtime_config.snapshot import get_scoped_request_snapshot

    snap = get_scoped_request_snapshot()
    if snap is not None:
        return snap.active_database()
    from local_rag.core.config_builder import get_active_rag_config

    return get_active_rag_config().active_database()


def active_bm25_path() -> Path:
    from local_rag.runtime_config.snapshot import get_scoped_request_snapshot

    snap = get_scoped_request_snapshot()
    if snap is not None:
        return snap.active_bm25_path(PROJECT_ROOT)
    from local_rag.core.config_builder import get_active_rag_config

    return get_active_rag_config().active_bm25_path()


def reload_runtime_config() -> dict[str, str]:
    from local_rag.runtime_config.resolver import reload_runtime_config as _reload
    return _reload()


def reload_from_env() -> dict[str, str]:
    from local_rag.runtime_config.resolver import reload_from_env as _reload_env
    return _reload_env()


def get_runtime_config() -> dict[str, str]:
    from local_rag.runtime_config.resolver import get_runtime_config as _get
    return _get()


def set_active_manifest(manifest: object | None) -> None:
    from local_rag.runtime_config.state import set_active_manifest as _set
    _set(manifest)


def get_active_manifest() -> object | None:
    from local_rag.runtime_config.state import get_active_manifest as _get
    return _get()


def __getattr__(name: str):
    """Fallback for RUNTIME_CONFIG_KEYS not declared at module level (lines 23–79).

    Existing keys are always in ``__dict__``; ``apply_config_to_module`` overwrites those
    entries. This hook only runs for future keys added to RUNTIME_CONFIG_KEYS without a
    matching module-level declaration.
    """
    from local_rag.core.config_builder import RUNTIME_CONFIG_KEYS, resolve_config_attr
    if name in RUNTIME_CONFIG_KEYS:
        return resolve_config_attr(name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class _ConfigModule(types.ModuleType):
    def __setattr__(self, name: str, value: object) -> None:
        from local_rag.core.config_builder import RUNTIME_CONFIG_KEYS
        if name in RUNTIME_CONFIG_KEYS:
            raise AttributeError(
                f"Direct mutation of config.{name} is disabled. "
                "Update env/manifest and call reload_runtime_config()."
            )
        super().__setattr__(name, value)


sys.modules[__name__].__class__ = _ConfigModule

