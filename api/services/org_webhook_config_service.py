"""Business logic for org webhook configuration."""

from __future__ import annotations

from local_rag.branding import app_display_name

from typing import Any

from api.jobs.ingest_webhooks import enqueue_ingest_webhook
from local_rag.db.org_webhook_config_store import (
    delete_org_webhook_config,
    effective_org_webhook_payload,
    upsert_org_webhook_config,
)
from local_rag.db.organization_store import ensure_organization


def _validate_https_url(url: str | None) -> str | None:
    value = (url or "").strip()
    if not value:
        return None
    if not value.startswith("https://"):
        raise ValueError("webhook_url must use https://")
    return value


def get_org_webhook(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    return effective_org_webhook_payload(org_id)


def put_org_webhook(
    org_id: str,
    *,
    webhook_url: str | None = None,
    webhook_secret: str | None = None,
    clear_secret: bool = False,
    timeout_seconds: int | None = None,
    max_attempts: int | None = None,
    backoff_seconds: list[int] | None = None,
    enabled: bool | None = None,
) -> dict[str, Any]:
    ensure_organization(org_id)
    upsert_org_webhook_config(
        org_id,
        webhook_url=_validate_https_url(webhook_url),
        webhook_secret_plain=webhook_secret,
        clear_secret=clear_secret,
        timeout_seconds=timeout_seconds,
        max_attempts=max_attempts,
        backoff_seconds=backoff_seconds,
        enabled=enabled,
    )
    return get_org_webhook(org_id)


def delete_org_webhook(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    delete_org_webhook_config(org_id)
    return get_org_webhook(org_id)


def test_org_webhook(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    payload = effective_org_webhook_payload(org_id)
    url = str(payload.get("webhook_url") or "").strip()
    if not url:
        raise ValueError("Configure a webhook URL before testing.")
    if not payload.get("enabled"):
        raise ValueError("Webhooks are disabled for this organization.")
    body = {
        "event": "ingest_webhook_test",
        "org_id": org_id,
        "status": "ok",
        "message": f"Test delivery from {app_display_name()}",
    }
    enqueue_ingest_webhook(url=url, body=body, org_id=org_id)
    return {"status": "sent", "webhook_url": url}
