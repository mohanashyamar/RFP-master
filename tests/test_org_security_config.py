"""Per-organization security policy."""

from __future__ import annotations

import pytest

from local_rag.db.org_security_config_types import OrgSecurityConfigRow
from local_rag.security.org_security_policy import (
    merge_strictest_security_policies,
    validate_password_against_policy,
    validate_password_for_org_ids,
)


def test_validate_password_against_policy_min_length() -> None:
    policy = OrgSecurityConfigRow(org_id="acme", password_min_length=12)
    with pytest.raises(ValueError, match="12 characters"):
        validate_password_against_policy("short", policy)


def test_validate_password_against_policy_complexity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENFORCE_LEGACY_PASSWORD_COMPOSITION", "true")
    policy = OrgSecurityConfigRow(
        org_id="acme",
        password_min_length=8,
        password_require_numbers=True,
        password_require_uppercase=True,
        password_require_special=True,
    )
    with pytest.raises(ValueError, match="number"):
        validate_password_against_policy("NoSpecialHere", policy)
    validate_password_against_policy("GoodPass1!", policy)


def test_merge_strictest_security_policies() -> None:
    strict = merge_strictest_security_policies(
        [
            OrgSecurityConfigRow(org_id="a", password_min_length=10, password_require_numbers=True),
            OrgSecurityConfigRow(org_id="b", password_min_length=14, password_require_special=True),
        ],
    )
    assert strict.password_min_length == 14
    assert strict.password_require_numbers is True
    assert strict.password_require_special is True


def test_validate_password_for_org_ids_uses_defaults_without_orgs() -> None:
    with pytest.raises(ValueError, match="15 characters"):
        validate_password_for_org_ids("tiny", [])


def test_validate_password_for_org_ids_uses_org_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = OrgSecurityConfigRow(org_id="acme", password_min_length=12)
    monkeypatch.setattr(
        "local_rag.security.org_security_policy.resolve_org_security_policy",
        lambda org_id: policy if org_id == "acme" else OrgSecurityConfigRow(org_id=org_id),
    )
    with pytest.raises(ValueError, match="12 characters"):
        validate_password_for_org_ids("shortpass", ["acme"])
