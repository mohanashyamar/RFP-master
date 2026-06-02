"""Strict HTTP-mode ingest contract tests."""

from __future__ import annotations

from unittest.mock import patch

import pytest


def test_open_chroma_for_index_requires_http_host(monkeypatch) -> None:
    monkeypatch.delenv("CHROMA_HOST", raising=False)
    from local_rag.vectorstore.chroma_client import open_chroma_for_index

    with pytest.raises(RuntimeError, match="CHROMA_HOST is required"):
        open_chroma_for_index(tenant="rfp", database="rfp_db")


def test_open_chroma_for_index_requires_tenant_database(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    monkeypatch.setenv("CHROMA_PORT", "8000")
    from local_rag.vectorstore.chroma_client import open_chroma_for_index

    with pytest.raises(ValueError, match="tenant and database"):
        open_chroma_for_index()


def test_open_chroma_for_index_uses_http_client(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    monkeypatch.setenv("CHROMA_PORT", "8000")
    from local_rag.vectorstore.chroma_client import open_chroma_for_index

    with patch(
        "local_rag.vectorstore.chroma_client.create_chroma_client",
        return_value=object(),
    ) as create_client:
        open_chroma_for_index(tenant="rfp", database="rfp_db")
    create_client.assert_called_once_with(tenant="rfp", database="rfp_db")
