"""Per-organization rate limit configuration."""

from __future__ import annotations

import pytest

from local_rag.db.org_rate_limit_resolve import resolve_rate_limit_policy
from local_rag.db.org_rate_limit_store import upsert_org_rate_limit_config
from local_rag.security.rate_limit.policy import RateLimitPolicyKind, policy_for_kind


@pytest.fixture
def postgres_org_rate_env(monkeypatch: pytest.MonkeyPatch, tmp_path):
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@127.0.0.1:1/test")
    yield


def test_resolve_rate_limit_policy_falls_back_without_org() -> None:
    base = policy_for_kind(RateLimitPolicyKind.GENERAL)
    resolved = resolve_rate_limit_policy(RateLimitPolicyKind.GENERAL, org_id=None)
    assert resolved.limit_per_minute == base.limit_per_minute


def test_resolve_rate_limit_policy_uses_org_row(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.db.org_rate_limit_types import OrgRateLimitConfigRow

    row = OrgRateLimitConfigRow(
        org_id="acme",
        general_per_minute=999,
        login_per_minute=11,
        ingest_start_per_minute=12,
        ingest_org_start_per_minute=33,
    )
    monkeypatch.setattr(
        "local_rag.db.org_rate_limit_resolve.get_org_rate_limit_config",
        lambda org_id: row if org_id == "acme" else None,
    )
    resolved = resolve_rate_limit_policy(RateLimitPolicyKind.INGEST_ORG_START, org_id="acme")
    assert resolved.limit_per_minute == 33


def test_upsert_org_rate_limit_config_requires_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    with pytest.raises(RuntimeError, match="postgres"):
        upsert_org_rate_limit_config(
            "acme",
            general_per_minute=120,
            login_per_minute=10,
            ingest_start_per_minute=10,
            ingest_org_start_per_minute=30,
        )
