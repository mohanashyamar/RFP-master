"""Env vs manifest drift helpers for runtime config validation."""

from __future__ import annotations

import os

from local_rag.core.config_registry import ALLOWED_CONFIG_KEYS, MANIFEST_ALWAYS_EMITS_KEYS


def collect_env_only_values() -> dict[str, str]:
    env_only: dict[str, str] = {}
    for key in os.environ:
        if key in ALLOWED_CONFIG_KEYS or key in MANIFEST_ALWAYS_EMITS_KEYS:
            raw = str(os.environ.get(key, "")).strip()
            if raw:
                env_only[key] = raw
    return env_only


def count_effective_env_overrides(
    manifest_updates: dict[str, str],
    *,
    build_effective_values,
) -> int:
    merged = build_effective_values()
    override_count = 0
    for key, env_val in os.environ.items():
        if key not in merged:
            continue
        if key in manifest_updates and str(env_val).strip() != manifest_updates.get(key, ""):
            if key not in MANIFEST_ALWAYS_EMITS_KEYS:
                override_count += 1
    return override_count
