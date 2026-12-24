"""Chroma HTTP org provisioning after server reset."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.vectorstore.chroma_client import (
    create_chroma_client,
    ensure_workspace_orgs_chroma,
    provision_org_chroma,
)


def test_provision_org_chroma_creates_missing_tenant_and_database(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    admin = MagicMock()
    seen = {"tenant": False, "database": False}

    def _get_tenant(*, name: str):
        if not seen["tenant"]:
            seen["tenant"] = True
            raise Exception("missing")
        return MagicMock()

    def _get_database(*, name: str, tenant: str):
        if not seen["database"]:
            seen["database"] = True
            raise Exception("missing")
        return MagicMock()

    admin.get_tenant.side_effect = _get_tenant
    admin.get_database.side_effect = _get_database

    with patch("local_rag.vectorstore.chroma_client._admin_client", return_value=admin):
        with patch("chromadb.HttpClient") as http_client:
            provision_org_chroma("org-a")
            admin.create_tenant.assert_called_once_with(name="org-a")
            admin.create_database.assert_called_once_with(name="org-a_db", tenant="org-a")
            create_chroma_client(tenant="org-a", database="org-a_db")
            http_client.assert_called_once()


def test_create_chroma_client_skips_provision_for_default_tenant(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    with patch("local_rag.vectorstore.chroma_client.provision_org_chroma") as provision:
        with patch("chromadb.HttpClient"):
            create_chroma_client()
    provision.assert_not_called()


def test_ensure_workspace_orgs_chroma_provisions_all(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    org_a = MagicMock()
    org_a.id = "org-a"
    org_b = MagicMock()
    org_b.id = "rfp"
    with patch("local_rag.workspace.org.list_organizations", return_value=[org_a, org_b]):
        with patch("local_rag.vectorstore.chroma_client.provision_org_chroma") as provision:
            ensured = ensure_workspace_orgs_chroma()
    assert ensured == ["org-a", "rfp"]
    assert provision.call_count == 2


def test_ensure_workspace_orgs_chroma_requires_http(monkeypatch) -> None:
    import pytest

    monkeypatch.delenv("CHROMA_HOST", raising=False)
    with pytest.raises(RuntimeError, match="CHROMA_HOST is required"):
        ensure_workspace_orgs_chroma()
