"""Startup validation for config registry parity and env/manifest drift."""

from __future__ import annotations

from typing import Any

from local_rag.logger import log
from local_rag.core.config_registry import (
    ALLOWED_CONFIG_KEYS,
    MANIFEST_ALWAYS_EMITS_KEYS,
    SETTINGS_SAVE_KEYS,
)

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
        log.warning(
            "SETTINGS_SAVE_KEYS not subset of ALLOWED_CONFIG_KEYS: %s",
            invalid_save,
        )

    from local_rag.runtime_config.validate_drift import (
        collect_env_only_values,
        count_effective_env_overrides,
    )

    manifest = get_request_manifest()
    drift: list[str] = []
    manifest_key_count = 0
    manifest_updates: dict[str, str] = {}
    if manifest is not None:
        manifest_updates = manifest_to_env_updates(manifest)
        manifest_key_count = len(manifest_updates)
        drift = env_manifest_drift_warnings(collect_env_only_values(), manifest_updates)

    for message in drift:
        log.warning("Config drift: %s", message)

    effective_env_overrides = 0
    if manifest is not None:
        effective_env_overrides = count_effective_env_overrides(
            manifest_updates,
            build_effective_values=build_effective_values,
        )

    summary = {
        "invalid_settings_save_keys": invalid_save,
        "manifest_key_count": manifest_key_count,
        "env_manifest_drift_warnings": drift,
        "effective_env_override_count": effective_env_overrides,
    }
    if log_summary and manifest is not None:
        log.info(
            "Active manifest applies %d settings; env-only effective overrides: %d",
            manifest_key_count,
            effective_env_overrides,
        )
    return summary
