"""Business logic for org telemetry config."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_telemetry_config_store import (
    delete_org_telemetry_config,
    effective_org_telemetry_payload,
    upsert_org_telemetry_config,
)
from local_rag.db.organization_store import ensure_organization


def get_org_telemetry(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    return effective_org_telemetry_payload(org_id)


def patch_org_telemetry(
    org_id: str,
    *,
    enabled: bool | None = None,
    otlp_endpoint: str | None = None,
    service_name: str | None = None,
    headers: dict[str, str] | None = None,
    clear_headers: bool = False,
) -> dict[str, Any]:
    ensure_organization(org_id)
    upsert_org_telemetry_config(
        org_id,
        enabled=enabled,
        otlp_endpoint=otlp_endpoint,
        service_name=service_name,
        headers_plain=headers,
        clear_headers=clear_headers,
    )
    return get_org_telemetry(org_id)


def delete_org_telemetry(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    delete_org_telemetry_config(org_id)
    return get_org_telemetry(org_id)
