"""Startup-frozen security mode flags."""

from __future__ import annotations

import os
from dataclasses import dataclass

_TRUE_VALUES = frozenset({"1", "true", "yes"})
_INSECURE_API_ACK_VALUE = "I_UNDERSTAND"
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


def _insecure_api_acknowledged() -> bool:
    return os.getenv("SMARTD_INSECURE_API_ACK", "").strip() == _INSECURE_API_ACK_VALUE


def _resolve_allow_insecure_api(
    *,
    allow_insecure_requested: bool,
    dev_mode: bool,
    allow_insecure_by_profile: bool,
) -> bool:
    if not allow_insecure_requested:
        return False
    if dev_mode:
        return True
    return allow_insecure_by_profile and _insecure_api_acknowledged()


def resolve_runtime_security_flags_from_env() -> RuntimeSecurityFlags:
    profile_name = os.getenv("CONFIG_PROFILE", "").strip().lower()
    deploy_profile = os.getenv("SMARTD_DEPLOY_PROFILE", "").strip().lower()
    dev_mode = _is_local_dev_deploy(deploy_profile)
    allow_insecure_raw = os.getenv("SMARTD_ALLOW_INSECURE_API", "")
    allow_insecure_requested = _as_bool(allow_insecure_raw)
    allow_insecure_by_profile = profile_name in _NON_PRODUCTION_INSECURE_ALLOWED_PROFILES
    allow_insecure_api = _resolve_allow_insecure_api(
        allow_insecure_requested=allow_insecure_requested,
        dev_mode=dev_mode,
        allow_insecure_by_profile=allow_insecure_by_profile,
    )
    return RuntimeSecurityFlags(
        dev_mode=dev_mode,
        profile_name=profile_name,
        allow_insecure_api=allow_insecure_api,
    )


def log_insecure_api_warning_if_enabled() -> None:
    """Emit a startup warning when insecure API mode is active."""
    flags = get_runtime_security_flags()
    if not flags.allow_insecure_api:
        return
    from local_rag.logger import log

    log.warning(
        "[security] SMARTD_ALLOW_INSECURE_API is active "
        "(CONFIG_PROFILE=%s, dev_mode=%s). "
        "Unauthenticated API requests bypass role enforcement.",
        flags.profile_name or "(unset)",
        flags.dev_mode,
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
