"""Local dev deploy detection for API and framework surfaces."""

from __future__ import annotations

from local_rag.runtime.security_flags import get_runtime_security_flags


def is_dev_mode() -> bool:
    """True when SMARTD_DEPLOY_PROFILE is a local dev stack (e.g. dev-docker)."""
    return get_runtime_security_flags().dev_mode
