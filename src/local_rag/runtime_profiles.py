"""Retrieval tuning profiles (strict / balanced / permissive)."""

from local_rag.inference.presets import (
    TUNING_BALANCED,
    TUNING_PERMISSIVE,
    TUNING_STRICT,
    apply_preset_to_updates,
)

PROFILE_STRICT = "strict"
PROFILE_BALANCED = "balanced"
PROFILE_PERMISSIVE = "permissive"

_PROFILE_MAP: dict[str, dict[str, str]] = {
    PROFILE_STRICT: TUNING_STRICT,
    PROFILE_BALANCED: TUNING_BALANCED,
    PROFILE_PERMISSIVE: TUNING_PERMISSIVE,
}


def profile_env_updates(profile: str) -> dict[str, str]:
    """Return env key updates for a named retrieval profile."""
    return dict(_PROFILE_MAP.get(profile.strip().lower(), TUNING_BALANCED))
