"""Workspace document explorer scope and filter behavior."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from local_rag.workspace.explorer import (
    ExplorerFilters,
    ExplorerListRequest,
    _allowed_project_ids,
    _scan_grouped_rows,
    list_scope_documents,
)


def test_list_scope_documents_returns_scoped_payload() -> None:
    request = ExplorerListRequest(
        scope_node_id="node-a861170c5c28",
        page=1,
        page_size=25,
        sort_by="source",
        sort_order="asc",
        filters=ExplorerFilters(filter_project_id="proposals"),
    )
    with patch("local_rag.workspace.explorer._scoped_grouped_rows") as mock_rows:
        mock_rows.return_value = [
            {
                "project_id": "proposals",
                "project_display_name": "Proposals (example)",
                "source": "Flagship Blog Rewritten.pdf",
                "doc_type": "pdf",
                "team": "",
                "doc_year": "",
                "corpus_type": "",
                "business_unit": "",
                "chunk_count": 8,
            },
        ]
        payload = list_scope_documents(request)
    assert payload["total"] == 1
    assert payload["items"][0]["source"] == "Flagship Blog Rewritten.pdf"
    mock_rows.assert_called_once()


def test_allowed_project_ids_rejects_collection_outside_scope() -> None:
    with pytest.raises(ValueError, match="outside the selected organization scope"):
        _allowed_project_ids("node-ce2444080057", "proposals")


def test_scan_grouped_rows_logs_missing_metadata(caplog: pytest.LogCaptureFixture) -> None:
    class DummyCollection:
        def get(self, **_kwargs):
            return {
                "ids": ["1", "2", "3"],
                "metadatas": [
                    {"project_id": "", "source": "a.pdf"},
                    {"project_id": "proposals", "source": ""},
                    {"project_id": "proposals", "source": "ok.pdf"},
                ],
            }

    with patch("local_rag.workspace.explorer.log.warning") as warn:
        rows = _scan_grouped_rows(
            collection=DummyCollection(),
            where=None,
            project_names={"proposals": "Proposals (example)"},
            source_query="",
            fallback_project_id="proposals",
        )
    assert len(rows) == 2
    sources = sorted(row["source"] for row in rows)
    assert sources == ["a.pdf", "ok.pdf"]
    assert warn.called
    assert "missing project_id/source" in warn.call_args.args[0]


def test_scan_grouped_rows_infers_project_id_from_collection_scope() -> None:
    class DummyCollection:
        def get(self, **_kwargs):
            return {
                "ids": ["1"],
                "metadatas": [
                    {"source": "legacy.pdf", "type": "pdf"},
                ],
            }

    rows = _scan_grouped_rows(
        collection=DummyCollection(),
        where=None,
        project_names={"proposals": "Proposals (example)"},
        source_query="",
        fallback_project_id="proposals",
    )
    assert len(rows) == 1
    assert rows[0]["project_id"] == "proposals"
    assert rows[0]["source"] == "legacy.pdf"
