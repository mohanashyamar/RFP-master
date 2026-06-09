"""Startup validation for config registry parity and env/manifest drift."""

from __future__ import annotations

import logging
import os
from typing import Any

from local_rag.core.config_registry import (
    ALLOWED_CONFIG_KEYS,
    MANIFEST_ALWAYS_EMITS_KEYS,
    SETTINGS_SAVE_KEYS,
)

logger = logging.getLogger(__name__)


def validate_settings_save_subset() -> list[str]:
    """Return keys in SETTINGS_SAVE_KEYS that are not API-allowed (regression guard)."""
    return sorted(SETTINGS_SAVE_KEYS - ALLOWED_CONFIG_KEYS)


def env_manifest_drift_warnings(
    env_values: dict[str, str],
    manifest_values: dict[str, str],
) -> list[str]:
    """Warn when .env sets keys that the active manifest always emits (no-op overrides)."""
    warnings: list[str] = []
    for key in sorted(MANIFEST_ALWAYS_EMITS_KEYS):
        env_raw = str(env_values.get(key, "")).strip()
        if not env_raw:
            continue
        manifest_raw = str(manifest_values.get(key, "")).strip()
        if not manifest_raw:
            continue
        if env_raw != manifest_raw:
            warnings.append(
                f"{key}: .env={env_raw!r} overridden by manifest={manifest_raw!r}",
            )
    return warnings


def validate_runtime_config(*, log_summary: bool = True) -> dict[str, Any]:
    """
    Run registry guards and optional env-vs-manifest drift checks.

    Returns a summary dict suitable for tests and startup logs.
    """
    from local_rag.runtime_config.resolver import build_effective_values
    from local_rag.runtime_config.state import get_request_manifest
    from local_rag.project.loader import manifest_to_env_updates

    invalid_save = validate_settings_save_subset()
    if invalid_save:
        logger.warning(
            "SETTINGS_SAVE_KEYS not subset of ALLOWED_CONFIG_KEYS: %s",
            invalid_save,
        )

    manifest = get_request_manifest()
    drift: list[str] = []
    manifest_key_count = 0
    if manifest is not None:
        manifest_updates = manifest_to_env_updates(manifest)
        manifest_key_count = len(manifest_updates)
        env_only: dict[str, str] = {}
        for key in os.environ:
            if key in ALLOWED_CONFIG_KEYS or key in MANIFEST_ALWAYS_EMITS_KEYS:
                raw = str(os.environ.get(key, "")).strip()
                if raw:
                    env_only[key] = raw
        drift = env_manifest_drift_warnings(env_only, manifest_updates)

    for message in drift:
        logger.warning("Config drift: %s", message)

    effective_env_overrides = 0
    if manifest is not None:
        merged = build_effective_values()
        manifest_updates = manifest_to_env_updates(manifest)
        for key, env_val in os.environ.items():
            if key not in merged:
                continue
            if key in manifest_updates and str(env_val).strip() != manifest_updates.get(key, ""):
                if key not in MANIFEST_ALWAYS_EMITS_KEYS:
                    effective_env_overrides += 1

    summary = {
        "invalid_settings_save_keys": invalid_save,
        "manifest_key_count": manifest_key_count,
        "env_manifest_drift_warnings": drift,
        "effective_env_override_count": effective_env_overrides,
    }
    if log_summary and manifest is not None:
        logger.info(
            "Active manifest applies %d settings; env-only effective overrides: %d",
            manifest_key_count,
            effective_env_overrides,
        )
    return summary
