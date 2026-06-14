"""Per-organization telemetry export configuration."""

from __future__ import annotations

import pytest

from local_rag.db.org_telemetry_config_resolve import resolve_org_telemetry_config
from local_rag.db.org_telemetry_config_types import OrgTelemetryConfigRow
from local_rag.db.org_telemetry_config_store import upsert_org_telemetry_config
from local_rag.telemetry.trace_export import trace_export_enabled


def test_resolve_org_telemetry_config_uses_org_row(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgTelemetryConfigRow(
        org_id="acme",
        enabled=True,
        otlp_endpoint="grpc://collector:4317",
        service_name="acme-rag",
        headers_enc=None,
        updated_at=None,
    )
    monkeypatch.setattr(
        "local_rag.db.org_telemetry_config_resolve.get_org_telemetry_config",
        lambda org_id: row if org_id == "acme" else None,
    )
    cfg = resolve_org_telemetry_config("acme")
    assert cfg.enabled is True
    assert cfg.otlp_endpoint == "grpc://collector:4317"
    assert cfg.service_name == "acme-rag"


def test_trace_export_enabled_for_org(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.db.org_telemetry_config_types import ResolvedTelemetryConfig

    monkeypatch.setattr(
        "local_rag.db.org_telemetry_config_resolve.resolve_org_telemetry_config",
        lambda org_id: ResolvedTelemetryConfig(
            org_id="acme",
            enabled=True,
            otlp_endpoint="grpc://collector:4317",
            service_name="acme-rag",
            headers={},
        ),
    )
    assert trace_export_enabled("acme") is True


def test_upsert_org_telemetry_config_requires_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    with pytest.raises(RuntimeError, match="postgres"):
        upsert_org_telemetry_config("acme", enabled=True)
