"""Config field registry types."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ConfigTier(str, Enum):
    PLATFORM = "platform"
    SECRET = "secret"
    MANIFEST = "manifest"
    SETTINGS_UI = "settings_ui"
    API_CONFIG = "api_config"
    PRESET = "preset"
    LEGACY = "legacy"
    INTERNAL = "internal"


@dataclass(frozen=True)
class ConfigFieldSpec:
    env_key: str
    tier: ConfigTier
    default: str
    rag_attr: str | None = None
    manifest_path: str | None = None
    manifest_always_emits: bool = False
    settings_save: bool = False
    api_put_allowed: bool = False
    live_apply_safe: bool = False
    requires_restart: bool = False
    secret: bool = False
    legacy_of: str | None = None
    env_merge: bool = True
    runtime_config: bool = True
