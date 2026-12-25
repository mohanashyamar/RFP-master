"""Cloudflare Turnstile bot-verification helper for public auth endpoints."""

from __future__ import annotations

import os
from typing import Any

import httpx
from fastapi import HTTPException, Request

from api.deps.client_ip import resolve_client_ip
from api.errors import ErrorCode, problem_detail
from local_rag.logger import log

TURNSTILE_SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TURNSTILE_TIMEOUT_SECONDS = 5.0
BOT_VERIFICATION_FAILED_CODE = "bot_verification_failed"


class TurnstileVerificationError(ValueError):
    """Raised when Cloudflare Turnstile verification fails."""

    def __init__(self, message: str = "Bot verification failed. Please complete the challenge and try again.") -> None:
        super().__init__(message)
        self.code = BOT_VERIFICATION_FAILED_CODE


def get_turnstile_site_key() -> str | None:
    """Return the configured Turnstile site key, or None when unconfigured."""
    value = os.getenv("TURNSTILE_SITE_KEY", "").strip()
    return value or None


def get_turnstile_secret_key() -> str | None:
    """Return the configured Turnstile secret key, or None when unconfigured."""
    value = os.getenv("TURNSTILE_SECRET_KEY", "").strip()
    return value or None


def is_turnstile_enabled() -> bool:
    """Turnstile server-side enforcement is active whenever TURNSTILE_SECRET_KEY is set."""
    return get_turnstile_secret_key() is not None


def verify_turnstile_token(
    token: str | None,
    *,
    remote_ip: str | None = None,
    timeout: float = TURNSTILE_TIMEOUT_SECONDS,
) -> None:
    """Verify a Cloudflare Turnstile response token.

    Gracefully no-ops ONLY when TURNSTILE_SECRET_KEY is unset.
    Strictly enforces verification whenever TURNSTILE_SECRET_KEY is configured.
    """
    secret = get_turnstile_secret_key()
    if not secret:
        return

    cleaned_token = (token or "").strip()
    if not cleaned_token:
        raise TurnstileVerificationError(
            "Please complete the security verification challenge and try again."
        )

    payload: dict[str, str] = {
        "secret": secret,
        "response": cleaned_token,
    }
    cleaned_ip = (remote_ip or "").strip()
    if cleaned_ip and cleaned_ip != "unknown":
        payload["remoteip"] = cleaned_ip

    try:
        response = httpx.post(
            TURNSTILE_SITEVERIFY_URL,
            data=payload,
            timeout=timeout,
        )
        response.raise_for_status()
        body: dict[str, Any] = response.json()
    except Exception as exc:
        log.warning("[turnstile] Siteverify request failed: %s", exc)
        raise TurnstileVerificationError(
            "Bot verification could not be completed. Please try again."
        ) from exc

    if body.get("success") is not True:
        error_codes = body.get("error-codes") or []
        log.info("[turnstile] Verification rejected error_codes=%s", error_codes)
        raise TurnstileVerificationError(
            "Bot verification failed. Please complete the challenge and try again."
        )


def require_turnstile_verification(token: str | None, *, request: Request) -> None:
    """FastAPI route helper that converts Turnstile failures to HTTP 400."""
    try:
        verify_turnstile_token(token, remote_ip=resolve_client_ip(request))
    except TurnstileVerificationError as exc:
        raise HTTPException(
            status_code=400,
            detail=problem_detail(
                code=ErrorCode.BOT_VERIFICATION_FAILED,
                detail=str(exc),
            ),
        ) from exc
