"""
api/routes/config.py
--------------------
Configuration management — read and write the project's .env file via REST.
Used by the UI configuration panel to persist settings without editing files.

GET merges disk `.env` with built-in defaults for each allowed key (unknown `.env`
keys are ignored in the JSON response so manual extras do not break PUT validation).

Keep `_BUILTIN_DEFAULTS` in sync with `os.getenv(..., default)` literals in
[`core/config.py`](core/config.py).
"""

import os
import sys
import threading
import time
from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from dotenv import dotenv_values, set_key
from local_rag.logger import log
from local_rag import config as core_config
from local_rag import vectorstore, reranker
from local_rag.settings_schema import ALLOWED_CONFIG_KEYS, BUILTIN_DEFAULTS
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_413,
    RESPONSE_415,
    RESPONSE_422,
    RESPONSE_500,
    RESPONSE_502,
    RESPONSE_503,
)


router = APIRouter(prefix="/api/config", tags=["config"])

_ENV_PATH = Path(__file__).parent.parent.parent / ".env"

# Keys that require an API restart to take effect (models are loaded once at startup).
_RESTART_REQUIRED_KEYS = {
    "EMBEDDING_MODEL", "RERANKER_MODEL",
    "LOCAL_EMBEDDING_FAMILY", "LOCAL_RERANKER_BACKEND",
    "RERANKER_LOAD_IN_4BIT", "RERANKER_LOAD_IN_8BIT",
    "RERANKER_QUANT_TYPE", "RERANKER_DEVICE_MAP",
    "COLLECTION_NAME",
}

_ALLOWED_KEYS = set(ALLOWED_CONFIG_KEYS)

_LIVE_APPLY_SAFE_KEYS = _ALLOWED_KEYS - _RESTART_REQUIRED_KEYS

_INGEST_ONLY_KEYS = {
    "INGEST_CHUNK_SIZE_TOKENS",
    "INGEST_CHUNK_OVERLAP_TOKENS",
    "INGEST_MIN_CHUNK_CHARS",
    "INGEST_CORPUS_TAGS",
    "INGEST_ENRICH_METADATA",
    "INGEST_PDF_TABLE_MODE",
    "INGEST_EXCEL_MARKDOWN_MODE",
}

def _normalized_env_value(value: str | None) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _env_values_equal(left: str | None, right: str | None) -> bool:
    return _normalized_env_value(left) == _normalized_env_value(right)


def _effective_disk_value(key: str, raw_disk: dict[str, str]) -> str:
    if key in raw_disk and raw_disk[key] is not None and str(raw_disk[key]).strip() != "":
        return str(raw_disk[key]).strip()
    return BUILTIN_DEFAULTS[key]


def _keys_with_value_changes(updates: dict[str, str], raw_disk: dict[str, str]) -> list[str]:
    changed: list[str] = []
    for key, new_value in updates.items():
        old_value = _effective_disk_value(key, raw_disk)
        if not _env_values_equal(old_value, new_value):
            changed.append(key)
    return sorted(changed)


def _reload_config_only() -> None:
    """Reload merged runtime config in-process (hot retrieval tuning, no model reload)."""
    from local_rag.config import reload_from_env
    reload_from_env()


def _reload_models() -> None:
    """Reload embedding/reranker weights and Chroma collection binding."""
    vectorstore.load()
    reranker.preload()


def _reload_runtime_components() -> None:
    """Full reload: config module + models (used after manual restart path)."""
    _reload_config_only()
    _reload_models()


def _merged_config_from_disk() -> dict[str, str]:
    """Effective config: resolver merge (manifest-first) for allowed keys."""
    from local_rag.config import get_runtime_config
    runtime = get_runtime_config()
    return {key: runtime.get(key, BUILTIN_DEFAULTS[key]) for key in sorted(_ALLOWED_KEYS)}


def _merged_after_updates(disk: dict[str, str], updates: dict[str, str]) -> dict[str, str]:
    base = _merged_config_from_disk()
    for key, value in updates.items():
        base[key] = value
    return base


@router.get("")
def get_config() -> dict[str, str]:
    """Return allowed keys only: `.env` values merged with built-in defaults when unset."""
    return _merged_config_from_disk()


class ConfigUpdate(BaseModel):
    updates: dict[str, str]


@router.put("", responses=RESPONSE_400)
def update_config(body: ConfigUpdate):
    """
    Write changed values back to the `.env` file.
    Only keys present in `updates` are written (partial saves supported).
    """
    if not _ENV_PATH.exists():
        _ENV_PATH.touch()

    bad_keys = set(body.updates.keys()) - _ALLOWED_KEYS
    if bad_keys:
        raise HTTPException(status_code=400, detail=f"Disallowed config keys: {sorted(bad_keys)}")

    raw_disk = dict(dotenv_values(_ENV_PATH)) if _ENV_PATH.exists() else {}
    merged_updates = dict(body.updates)
    value_changed_keys = _keys_with_value_changes(merged_updates, raw_disk)

    for key in value_changed_keys:
        value = merged_updates[key]
        set_key(str(_ENV_PATH), key, value, quote_mode="auto")
        os.environ[key] = value

    _SENSITIVE = {"KEY", "TOKEN", "SECRET", "PASSWORD"}
    logged = {
        k: "***" if any(s in k.upper() for s in _SENSITIVE) else merged_updates[k]
        for k in value_changed_keys
    }
    if logged:
        log.info(f"CONFIG updated: {logged}")
    else:
        log.info("CONFIG save: no value changes detected")

    restart_required_keys = sorted(set(value_changed_keys) & _RESTART_REQUIRED_KEYS)
    live_apply_keys = sorted(set(value_changed_keys) & _LIVE_APPLY_SAFE_KEYS)
    reingest_recommended_keys = sorted(set(value_changed_keys) & _INGEST_ONLY_KEYS)
    restart_required = bool(restart_required_keys)
    applied_live = False
    if value_changed_keys:
        _reload_config_only()
        if live_apply_keys and not restart_required:
            applied_live = True
    return {
        "status": "saved",
        "changed_keys": value_changed_keys,
        "updated": value_changed_keys,
        "restart_required": restart_required,
        "restart_required_keys": restart_required_keys,
        "reingest_recommended": bool(reingest_recommended_keys),
        "reingest_recommended_keys": reingest_recommended_keys,
        "applied_live": applied_live,
        "applied_live_keys": live_apply_keys if applied_live else [],
    }


@router.post("/restart")
def restart_api():
    """
    Gracefully exit with sentinel code 3.
    app.py detects this exit code and relaunches the API process so the
    new .env values are picked up from disk.
    """
    log.info("API restart triggered via UI — exiting with restart sentinel")
    threading.Thread(target=lambda: (time.sleep(0.4), sys.exit(3)), daemon=True).start()
    return {"status": "restarting"}


@router.post("/restart-all")
def restart_all_services():
    """
    Gracefully exit with sentinel code 4.
    app.py can detect this code and relaunch API + MCP (when managed by the same app.py session).
    """
    log.info("Full restart triggered via UI — exiting with restart-all sentinel")
    threading.Thread(target=lambda: (time.sleep(0.4), sys.exit(4)), daemon=True).start()
    return {"status": "restarting_all"}
