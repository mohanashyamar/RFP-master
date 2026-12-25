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
import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps.admin import require_platform_admin
from dotenv import dotenv_values, set_key
from local_rag.logger import log
from local_rag.security.request_principal import get_request_principal
from local_rag import config as core_config
from local_rag import vectorstore, reranker
from local_rag.runtime.restart_signals import RestartKind, request_restart
from local_rag.core.config_registry import (
    ALLOWED_CONFIG_KEYS,
    SECRET_ENV_KEYS,
    LIVE_APPLY_SAFE_KEYS,
    RESTART_REQUIRED_KEYS,
)
from local_rag.settings_schema import BUILTIN_DEFAULTS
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
_RESTART_REQUIRED_KEYS = RESTART_REQUIRED_KEYS

_ALLOWED_KEYS = set(ALLOWED_CONFIG_KEYS)

_LIVE_APPLY_SAFE_KEYS = LIVE_APPLY_SAFE_KEYS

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



@router.get("")
def get_config(
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, str]:
    """Return allowed keys only: `.env` values merged with built-in defaults when unset."""
    values = _merged_config_from_disk()
    return {
        key: ("***" if key in SECRET_ENV_KEYS and values.get(key) else values[key])
        for key in values
    }


class ConfigUpdate(BaseModel):
    updates: dict[str, str]


def _persist_config_updates(value_changed_keys: list[str], merged_updates: dict[str, str]) -> None:
    for key in value_changed_keys:
        value = merged_updates[key]
        set_key(str(_ENV_PATH), key, value, quote_mode="auto")
        os.environ[key] = value


def _log_config_update(value_changed_keys: list[str], merged_updates: dict[str, str]) -> None:
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    sensitive_markers = {"KEY", "TOKEN", "SECRET", "PASSWORD"}
    logged = {
        key: "***" if any(marker in key.upper() for marker in sensitive_markers) else merged_updates[key]
        for key in value_changed_keys
    }
    if logged:
        log.info("Config updated keys=%s actor=%s", logged, actor or "api-key")
        return
    log.info("Config save: no value changes detected actor=%s", actor or "api-key")


def _apply_config_reload(value_changed_keys: list[str]) -> tuple[list[str], bool]:
    restart_required_keys = sorted(set(value_changed_keys) & _RESTART_REQUIRED_KEYS)
    live_apply_keys = sorted(set(value_changed_keys) & _LIVE_APPLY_SAFE_KEYS)
    restart_required = bool(restart_required_keys)
    applied_live = False
    reloaded = False
    if value_changed_keys:
        try:
            _reload_config_only()
            reloaded = True
        except Exception as exc:
            log.error("Config reload failed after disk write keys=%s error=%s", value_changed_keys, exc, exc_info=True)
        if live_apply_keys and not restart_required and reloaded:
            applied_live = True
    return live_apply_keys, applied_live


@router.put("", responses=merge_responses(RESPONSE_400, RESPONSE_403))
def update_config(
    body: ConfigUpdate,
    _: Annotated[None, Depends(require_platform_admin)],
):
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
    merged_updates = {
        key: value
        for key, value in body.updates.items()
        if not (key in SECRET_ENV_KEYS and value == "***")
    }
    value_changed_keys = _keys_with_value_changes(merged_updates, raw_disk)
    _persist_config_updates(value_changed_keys, merged_updates)
    _log_config_update(value_changed_keys, merged_updates)
    live_apply_keys, applied_live = _apply_config_reload(value_changed_keys)
    restart_required_keys = sorted(set(value_changed_keys) & _RESTART_REQUIRED_KEYS)
    restart_required = bool(restart_required_keys)
    return {
        "status": "saved",
        "changed_keys": value_changed_keys,
        "updated": value_changed_keys,
        "restart_required": restart_required,
        "restart_required_keys": restart_required_keys,
        "reingest_recommended": False,
        "reingest_recommended_keys": [],
        "applied_live": applied_live,
        "applied_live_keys": live_apply_keys if applied_live else [],
    }


@router.post("/restart", responses=RESPONSE_403)
def restart_api(_: Annotated[None, Depends(require_platform_admin)]):
    """
    Gracefully exit with sentinel code 3.
    Under Docker/K8s the orchestrator should restart the container so new .env values load.
    """
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    log.info("API restart triggered actor=%s", actor or "api-key")
    request_restart(RestartKind.API)
    return {"status": "restarting"}


@router.post("/restart-all", responses=RESPONSE_403)
def restart_all_services(_: Annotated[None, Depends(require_platform_admin)]):
    """
    Gracefully exit with sentinel code 4.
    Under Docker/K8s the orchestrator should restart API and MCP services.
    """
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    log.info("Full restart (API+MCP) triggered actor=%s", actor or "api-key")
    request_restart(RestartKind.API_AND_MCP)
    return {"status": "restarting_all"}
