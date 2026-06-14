"""Types for per-organization webhook configuration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


DEFAULT_WEBHOOK_TIMEOUT_SECONDS = 10
DEFAULT_WEBHOOK_MAX_ATTEMPTS = 3
DEFAULT_WEBHOOK_BACKOFF_SECONDS: tuple[int, ...] = (5, 30, 120)


@dataclass(frozen=True)
class OrgWebhookConfigRow:
    org_id: str
    webhook_url: str | None = None
    webhook_secret_enc: str | None = None
    timeout_seconds: int = DEFAULT_WEBHOOK_TIMEOUT_SECONDS
    max_attempts: int = DEFAULT_WEBHOOK_MAX_ATTEMPTS
    backoff_seconds: tuple[int, ...] = DEFAULT_WEBHOOK_BACKOFF_SECONDS
    enabled: bool = True
    updated_at: datetime | None = None


@dataclass(frozen=True)
class WebhookDeliveryPolicy:
    secret: bytes
    timeout_seconds: float
    max_attempts: int
    backoff_seconds: tuple[int, ...]
