"""Merge config layers and refresh ``local_rag.config`` module globals."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from local_rag.settings_schema import ALLOWED_CONFIG_KEYS, BUILTIN_DEFAULTS

# ``local_rag/config.py`` lives at ``src/local_rag/`` — repo root is one level above ``src/``.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent

# Keys beyond bench ALLOWED_CONFIG_KEYS that the kernel reads from env/manifest.
_EXTRA_RUNTIME_KEYS: frozenset[str] = frozenset({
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
})

RUNTIME_STRING_KEYS: frozenset[str] = frozenset(ALLOWED_CONFIG_KEYS) | _EXTRA_RUNTIME_KEYS

_EXTRA_DEFAULTS: dict[str, str] = {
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
    "INGEST_ENRICH_METADATA": "false",
}

_runtime_cache: dict[str, str] = {}


def project_root() -> Path:
    return _PROJECT_ROOT


def resolved_project_root(values: dict[str, str] | None = None) -> Path:
    """Repo root from merged config (env ``PROJECT_ROOT`` overrides install path)."""
    merged = values if values is not None else build_effective_values()
    raw = str(merged.get("PROJECT_ROOT", "")).strip()
    if not raw:
        return _PROJECT_ROOT
    path = Path(raw)
    if path.is_absolute():
        return path.resolve()
    return (_PROJECT_ROOT / path).resolve()


def build_effective_values() -> dict[str, str]:
    """Merge defaults → profile → env → active manifest (or bench path overrides)."""
    from local_rag.runtime_config.profile import load_deployment_profile
    from local_rag.runtime_config.state import get_active_manifest, get_request_manifest
    from local_rag.project.loader import manifest_to_env_updates

    merged: dict[str, str] = dict(BUILTIN_DEFAULTS)
    merged.update(_EXTRA_DEFAULTS)
    profile_name = os.getenv("CONFIG_PROFILE", "").strip() or None
    merged.update(load_deployment_profile(_PROJECT_ROOT, profile_name))
    for key in RUNTIME_STRING_KEYS:
        raw = os.environ.get(key)
        if raw is not None and str(raw).strip() != "":
            merged[key] = str(raw).strip()

    from local_rag.bench.context import is_bench_runtime
    from local_rag.bench.paths import bench_env_overrides

    bench_ingest = os.environ.get("RFP_BENCH_INGEST", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    if is_bench_runtime() or bench_ingest:
        merged.update(bench_env_overrides())
        return merged

    manifest = get_active_manifest()
    if manifest is not None:
        merged.update(manifest_to_env_updates(manifest))
    request_manifest = get_request_manifest()
    if request_manifest is not None:
        merged.update(manifest_to_env_updates(request_manifest))
    return merged


def get_runtime_config() -> dict[str, str]:
    """Last merged string map (allowed + infra keys)."""
    if not _runtime_cache:
        return build_effective_values()
    return dict(_runtime_cache)


def get_runtime_settings():
    """Immutable snapshot of merged runtime config (prefer over mutating ``local_rag.config``)."""
    from local_rag.runtime_config.runtime_settings import runtime_settings_from_dict
    return runtime_settings_from_dict(get_runtime_config())


def reload_runtime_config() -> dict[str, str]:
    """Rebuild merge layers and sync ``local_rag.config`` module."""
    global _runtime_cache
    values = build_effective_values()
    _runtime_cache = dict(values)
    from local_rag.runtime_config.snapshot import RuntimeSnapshot, set_global_snapshot
    set_global_snapshot(RuntimeSnapshot.from_values(values))
    from local_rag.runtime_config.sync import sync_config_module
    import local_rag.config as config_mod
    sync_config_module(config_mod, values)
    try:
        from local_rag.settings import clear_settings_cache
        clear_settings_cache()
    except ImportError:
        pass
    try:
        from local_rag.core.config_builder import refresh_active_rag_config
        refresh_active_rag_config()
    except ImportError:
        pass
    from local_rag.db_crypto import invalidate_key_cache_if_changed

    invalidate_key_cache_if_changed(values.get("RFP_DB_ENCRYPTION_KEY", ""))
    try:
        from local_rag.logger import configure_log_dir

        log_raw = values.get("LOG_DIR", "").strip()
        if log_raw:
            from pathlib import Path

            from local_rag.core.config_builder import get_active_rag_config

            root = get_active_rag_config().storage.project_root
            path = Path(log_raw)
            configure_log_dir(path if path.is_absolute() else root / path)
        else:
            configure_log_dir()
    except ImportError:
        pass
    return values


def reload_from_env() -> dict[str, str]:
    """Bench hot reload after .env PUT (same as full reload)."""
    return reload_runtime_config()
