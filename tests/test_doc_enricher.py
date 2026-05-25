"""Document metadata enrichment at ingest."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from local_rag.ingest.doc_enricher import (
    _parse_enrichment_json,
    enrich_chunk_payloads,
    is_enrich_metadata_enabled,
)


def test_parse_enrichment_json_filters_allowed_keys() -> None:
    raw = '{"team": "infosec", "doc_year": "2024", "corpus_type": "policy", "extra": "drop"}'
    tags = _parse_enrichment_json(raw)
    assert tags == {"team": "infosec", "doc_year": "2024", "corpus_type": "policy"}
    assert "extra" not in tags


def test_parse_enrichment_json_from_markdown_wrapped() -> None:
    raw = 'Here is the JSON:\n{"team": "legal", "doc_year": "", "corpus_type": "compliance"}'
    tags = _parse_enrichment_json(raw)
    assert tags["team"] == "legal"
    assert tags["corpus_type"] == "compliance"


def test_enrich_disabled_returns_unchanged() -> None:
    chunks = [{"embed_text": "x" * 50, "content_hash": "h1"}]
    with patch("local_rag.ingest.doc_enricher.is_enrich_metadata_enabled", return_value=False):
        out = enrich_chunk_payloads(Path("doc.txt"), chunks)
    assert "doc_tags" not in out[0]


def test_enrich_attaches_doc_tags(monkeypatch, tmp_path: Path) -> None:
    doc = tmp_path / "policy.txt"
    doc.write_text("Data retention policy for enterprise customers in 2024.", encoding="utf-8")
    chunks = [
        {
            "embed_text": "chunk one " * 10,
            "content_hash": "abc",
            "page": 1,
            "total": 1,
            "heading": "",
        },
    ]
    monkeypatch.setattr("local_rag.ingest.doc_enricher.is_enrich_metadata_enabled", lambda: True)
    with patch(
        "local_rag.ingest.doc_enricher.extract_document_tags",
        return_value={"team": "infosec", "doc_year": "2024"},
    ):
        out = enrich_chunk_payloads(doc, chunks)
    assert out[0]["doc_tags"] == {"team": "infosec", "doc_year": "2024"}


def test_is_enrich_metadata_enabled_reads_config() -> None:
    from unittest.mock import MagicMock, patch

    mock_cfg = MagicMock()
    mock_cfg.return_value.ingest.enrich_metadata = True
    with patch("local_rag.ingest.doc_enricher.active_rag_config", mock_cfg):
        assert is_enrich_metadata_enabled() is True
