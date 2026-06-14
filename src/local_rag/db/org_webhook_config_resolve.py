"""Resolve webhook delivery policy with per-org overrides."""

from __future__ import annotations

import os

from local_rag.db.org_webhook_config_store import decrypt_org_webhook_secret, get_org_webhook_config
from local_rag.db.org_webhook_config_types import (
    DEFAULT_WEBHOOK_BACKOFF_SECONDS,
    DEFAULT_WEBHOOK_MAX_ATTEMPTS,
    DEFAULT_WEBHOOK_TIMEOUT_SECONDS,
    WebhookDeliveryPolicy,
)


def _resolve_org_id(org_id: str | None) -> str:
    oid = (org_id or "").strip()
    if oid:
        return oid
    try:
        from local_rag.org.context import get_active_org_id

        return (get_active_org_id() or "").strip()
    except Exception:
        return ""


def _global_webhook_secret() -> bytes:
    return os.getenv("INGEST_WEBHOOK_SECRET", "").strip().encode("utf-8")


def resolve_webhook_delivery_policy(org_id: str | None = None) -> WebhookDeliveryPolicy:
    oid = _resolve_org_id(org_id)
    row = get_org_webhook_config(oid) if oid else None
    secret = b""
    if row is not None and row.enabled:
        secret = decrypt_org_webhook_secret(row).encode("utf-8")
    if not secret:
        secret = _global_webhook_secret()
    timeout = float(
        row.timeout_seconds
        if row is not None
        else os.getenv("INGEST_WEBHOOK_TIMEOUT_SECONDS", str(DEFAULT_WEBHOOK_TIMEOUT_SECONDS))
    )
    max_attempts = row.max_attempts if row is not None else DEFAULT_WEBHOOK_MAX_ATTEMPTS
    backoff = row.backoff_seconds if row is not None else DEFAULT_WEBHOOK_BACKOFF_SECONDS
    return WebhookDeliveryPolicy(
        secret=secret,
        timeout_seconds=timeout,
        max_attempts=max_attempts,
        backoff_seconds=backoff,
    )
