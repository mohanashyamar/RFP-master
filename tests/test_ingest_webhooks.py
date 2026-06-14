"""Per-organization ingest webhook delivery."""

from __future__ import annotations

import hashlib
import hmac

import pytest

from api.jobs.ingest_webhooks import sign_webhook_payload
from local_rag.db.org_webhook_config_resolve import resolve_webhook_delivery_policy
from local_rag.db.org_webhook_config_types import OrgWebhookConfigRow, WebhookDeliveryPolicy


def test_sign_webhook_payload_uses_org_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = WebhookDeliveryPolicy(
        secret=b"org-secret",
        timeout_seconds=10.0,
        max_attempts=3,
        backoff_seconds=(5, 30, 120),
    )
    monkeypatch.setattr(
        "api.jobs.ingest_webhooks.resolve_webhook_delivery_policy",
        lambda org_id: policy,
    )
    payload = b'{"event":"test"}'
    expected = hmac.new(b"org-secret", payload, hashlib.sha256).hexdigest()
    assert sign_webhook_payload(payload, org_id="acme") == f"sha256={expected}"


def test_sign_webhook_payload_empty_without_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = WebhookDeliveryPolicy(
        secret=b"",
        timeout_seconds=10.0,
        max_attempts=3,
        backoff_seconds=(5, 30, 120),
    )
    monkeypatch.setattr(
        "api.jobs.ingest_webhooks.resolve_webhook_delivery_policy",
        lambda org_id: policy,
    )
    assert sign_webhook_payload(b"{}", org_id="acme") == ""


def test_resolve_webhook_delivery_policy_prefers_org_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgWebhookConfigRow(
        org_id="acme",
        webhook_secret_enc="plain-secret",
        enabled=True,
        timeout_seconds=15,
        max_attempts=5,
        backoff_seconds=(2, 4),
    )
    monkeypatch.setattr(
        "local_rag.db.org_webhook_config_resolve.get_org_webhook_config",
        lambda org_id: row if org_id == "acme" else None,
    )
    monkeypatch.setattr(
        "local_rag.db.org_webhook_config_resolve.decrypt_org_webhook_secret",
        lambda r: "per-org-key",
    )
    monkeypatch.setenv("INGEST_WEBHOOK_SECRET", "global-key")
    policy = resolve_webhook_delivery_policy("acme")
    assert policy.secret == b"per-org-key"
    assert policy.timeout_seconds == 15.0
    assert policy.max_attempts == 5
    assert policy.backoff_seconds == (2, 4)


def test_resolve_webhook_delivery_policy_falls_back_to_global(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "local_rag.db.org_webhook_config_resolve.get_org_webhook_config",
        lambda org_id: None,
    )
    monkeypatch.setenv("INGEST_WEBHOOK_SECRET", "global-key")
    policy = resolve_webhook_delivery_policy("acme")
    assert policy.secret == b"global-key"


def test_put_org_webhook_rejects_non_https() -> None:
    from api.services.org_webhook_config_service import put_org_webhook

    with pytest.raises(ValueError, match="https"):
        put_org_webhook("acme", webhook_url="http://example.com/hook")
