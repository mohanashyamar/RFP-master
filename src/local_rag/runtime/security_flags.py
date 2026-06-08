"""Startup-frozen security mode flags."""

from __future__ import annotations

import os
from dataclasses import dataclass

_TRUE_VALUES = frozenset({"1", "true", "yes"})
_PRODUCTION_PROFILE_VALUES = frozenset({"prod", "production", "staging"})
_NON_PRODUCTION_INSECURE_ALLOWED_PROFILES = frozenset({"dev", "development", "test", "testing", "local"})
_LOCAL_DEV_DEPLOY_PROFILES = frozenset({"dev-docker", "dev", "local"})


@dataclass(frozen=True)
class RuntimeSecurityFlags:
    dev_mode: bool
    profile_name: str
    allow_insecure_api: bool


_FLAGS: RuntimeSecurityFlags | None = None


def _as_bool(raw: str) -> bool:
    return raw.strip().lower() in _TRUE_VALUES


def _is_local_dev_deploy(deploy_profile: str) -> bool:
    profile = deploy_profile.strip().lower()
    if not profile:
        return False
    return profile in _LOCAL_DEV_DEPLOY_PROFILES


def resolve_runtime_security_flags_from_env() -> RuntimeSecurityFlags:
    profile_name = os.getenv("CONFIG_PROFILE", "").strip().lower()
    deploy_profile = os.getenv("SMARTD_DEPLOY_PROFILE", "").strip().lower()
    dev_mode = _is_local_dev_deploy(deploy_profile)
    allow_insecure_raw = os.getenv("SMARTD_ALLOW_INSECURE_API", "")
    allow_insecure_requested = _as_bool(allow_insecure_raw)
    allow_insecure_by_profile = profile_name in _NON_PRODUCTION_INSECURE_ALLOWED_PROFILES
    allow_insecure_api = allow_insecure_requested and (dev_mode or allow_insecure_by_profile)
    return RuntimeSecurityFlags(
        dev_mode=dev_mode,
        profile_name=profile_name,
        allow_insecure_api=allow_insecure_api,
    )


def freeze_runtime_security_flags() -> RuntimeSecurityFlags:
    global _FLAGS
    if _FLAGS is None:
        _FLAGS = resolve_runtime_security_flags_from_env()
    return _FLAGS


def get_runtime_security_flags() -> RuntimeSecurityFlags:
    if _FLAGS is not None:
        return _FLAGS
    return resolve_runtime_security_flags_from_env()


def reset_runtime_security_flags_for_tests() -> None:
    global _FLAGS
    _FLAGS = None
