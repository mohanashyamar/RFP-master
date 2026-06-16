"""MCP tools for organization webhook configuration."""

from __future__ import annotations

import json
import threading
from typing import Any

from api.services import org_webhook_config_service as webhook_svc
from services.mcp_gateway.rbac import assert_mcp_org_admin, assert_mcp_org_reader
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, require_postgres, resolve_org


def _opt_str(raw: str) -> str | None:
    return raw if (raw or "").strip() else None


def _opt_int(raw: int) -> int | None:
    return raw if raw > 0 else None


def _opt_bool(raw: str) -> bool | None:
    value = (raw or "").strip().lower()
    if not value:
        return None
    return value in {"1", "true", "yes"}


def _get_org_webhook_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_reader(oid):
        return deny
    if msg := require_postgres():
        return msg
    try:
        payload = webhook_svc.get_org_webhook(oid)
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_get_org_webhook", oid)
    return format_json(payload)


def _set_org_webhook_impl(
    startup_done: threading.Event,
    org_id: str = "",
    webhook_url: str = "",
    webhook_secret: str = "",
    clear_secret: bool = False,
    timeout_seconds: int = 0,
    max_attempts: int = 0,
    backoff_seconds_json: str = "",
    enabled: str = "",
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    backoff: list[int] | None = None
    if (backoff_seconds_json or "").strip():
        try:
            parsed = json.loads(backoff_seconds_json)
        except json.JSONDecodeError as exc:
            return f"[ERROR] backoff_seconds_json invalid: {exc}"
        if not isinstance(parsed, list):
            return "[ERROR] backoff_seconds_json must be a JSON array"
        backoff = [int(x) for x in parsed]
    try:
        payload = webhook_svc.put_org_webhook(
            oid,
            webhook_url=_opt_str(webhook_url),
            webhook_secret=_opt_str(webhook_secret),
            clear_secret=clear_secret,
            timeout_seconds=_opt_int(timeout_seconds),
            max_attempts=_opt_int(max_attempts),
            backoff_seconds=backoff,
            enabled=_opt_bool(enabled),
        )
    except ValueError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_set_org_webhook", oid)
    return format_json(payload)


def _test_org_webhook_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    try:
        payload = webhook_svc.test_org_webhook(oid)
    except ValueError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_test_org_webhook", oid)
    return format_json(payload)


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def get_org_webhook(org_id: str = "") -> str:
        """Get webhook configuration for an organization (secrets redacted)."""
        return _get_org_webhook_impl(startup_done, org_id)

    @mcp.tool()
    def set_org_webhook(
        org_id: str = "",
        webhook_url: str = "",
        webhook_secret: str = "",
        clear_secret: bool = False,
        timeout_seconds: int = 0,
        max_attempts: int = 0,
        backoff_seconds_json: str = "",
        enabled: str = "",
    ) -> str:
        """Create or update org webhook settings (org admin). Empty strings leave fields unchanged."""
        return _set_org_webhook_impl(
            startup_done,
            org_id,
            webhook_url,
            webhook_secret,
            clear_secret,
            timeout_seconds,
            max_attempts,
            backoff_seconds_json,
            enabled,
        )

    @mcp.tool()
    def test_org_webhook(org_id: str = "") -> str:
        """Send a test webhook payload for an organization (org admin)."""
        return _test_org_webhook_impl(startup_done, org_id)
