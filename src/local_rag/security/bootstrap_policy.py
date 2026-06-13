"""When bootstrap users may be auto-provisioned (dev escape hatch only)."""

from __future__ import annotations

import os

from local_rag.logger import log
from local_rag.runtime.dev_mode import is_dev_mode

_TRUE_VALUES = frozenset({"1", "true", "yes"})
_PRODUCTION_DEPLOY_PROFILES = frozenset({"prod-docker", "prod", "production", "staging"})


def _bootstrap_flag_enabled() -> bool:
    return os.getenv("SMARTD_ENABLE_BOOTSTRAP_USERS", "").strip().lower() in _TRUE_VALUES


def is_bootstrap_users_enabled() -> bool:
    """True only when explicitly enabled on a local dev deploy profile."""
    return _bootstrap_flag_enabled() and is_dev_mode()


def bootstrap_env_violations() -> list[str]:
    """Reject bootstrap flags on production-like deploy profiles."""
    if not _bootstrap_flag_enabled():
        return []
    deploy_profile = os.getenv("SMARTD_DEPLOY_PROFILE", "").strip().lower()
    if deploy_profile in _PRODUCTION_DEPLOY_PROFILES or not is_dev_mode():
        violations = [
            "SMARTD_ENABLE_BOOTSTRAP_USERS is only allowed when "
            "SMARTD_DEPLOY_PROFILE is a local dev stack (e.g. dev-docker)."
        ]
        log.error(
            "[security] Bootstrap enabled on production profile — immediate risk: %s",
            violations,
        )
        return violations
    return []


def maybe_ensure_bootstrap_users() -> None:
    """Create default vendor/org admins when the dev escape hatch is enabled."""
    if not is_bootstrap_users_enabled():
        return
    from local_rag.security.bootstrap_users import ensure_bootstrap_users

    ensure_bootstrap_users()
