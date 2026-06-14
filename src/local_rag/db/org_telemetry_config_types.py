"""Types for per-organization OTLP telemetry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class OrgTelemetryConfigRow:
    org_id: str
    enabled: bool
    otlp_endpoint: str | None
    service_name: str | None
    headers_enc: str | None
    updated_at: datetime | None


@dataclass(frozen=True)
class ResolvedTelemetryConfig:
    org_id: str | None
    enabled: bool
    otlp_endpoint: str | None
    service_name: str
    headers: dict[str, str]
