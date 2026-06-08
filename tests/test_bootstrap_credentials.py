"""Tests for portal bootstrap credential resolution."""

from __future__ import annotations

import pytest

from local_rag.security.bootstrap_credentials import (
    BOOTSTRAP_USERNAME,
    VENDOR_BOOTSTRAP_EMAIL,
    org_bootstrap_email,
    resolve_portal_login_email,
)


def test_org_bootstrap_email() -> None:
    assert org_bootstrap_email("Default") == "admin@org.default.local"


def test_resolve_vendor_portal_email() -> None:
    assert resolve_portal_login_email(portal="vendor", username=BOOTSTRAP_USERNAME) == VENDOR_BOOTSTRAP_EMAIL


def test_resolve_org_portal_email() -> None:
    assert (
        resolve_portal_login_email(portal="org", username="Admin", org_id="acme")
        == "admin@org.acme.local"
    )


def test_resolve_portal_rejects_unknown_username() -> None:
    with pytest.raises(ValueError, match="Invalid credentials"):
        resolve_portal_login_email(portal="vendor", username="root")


def test_resolve_org_requires_org_id() -> None:
    with pytest.raises(ValueError):
        resolve_portal_login_email(portal="org", username=BOOTSTRAP_USERNAME, org_id="")
