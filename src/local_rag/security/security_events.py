"""Structured server-side security event logging."""

from __future__ import annotations

from local_rag.logger import log


def log_auth_login_failure(
    *,
    email: str,
    reason: str,
    client_ip: str,
) -> None:
    log.warning(
        "[security] auth.login.failure email=%s reason=%s client_ip=%s",
        email,
        reason,
        client_ip,
    )
