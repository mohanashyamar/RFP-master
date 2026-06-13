"""Phase 3 scale and ecosystem tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.formatting.token_budget import count_tokens, default_max_context_tokens, trim_results_to_token_budget
from local_rag.formatting.xml_delimited import XmlDelimitedFormatter
from local_rag.ingest.reembed_migration import shadow_collection_name
from local_rag.ingest.source_mtime import source_last_modified_iso
from local_rag.vectorstore.query_cache import HybridQueryCache, query_cache_enabled


class _Result:
    def __init__(self, document: str, *, score: float = 1.0) -> None:
        self.document = document
        self.rerank_score = score
        self.vector_score = score
        self.source = "doc.txt"
        self.page = 1


def test_shadow_collection_name_appends_v2() -> None:
    assert shadow_collection_name("rfp_kb") == "rfp_kb_v2"
    assert shadow_collection_name("rfp_kb_v2") == "rfp_kb_v2"


def test_source_last_modified_iso_from_file(tmp_path: Path) -> None:
    target = tmp_path / "sample.txt"
    target.write_text("hello", encoding="utf-8")
    value = source_last_modified_iso(target)
    assert value is not None
    assert value.endswith("Z")
    assert "T" in value


def test_source_last_modified_iso_missing_file_returns_none(tmp_path: Path) -> None:
    missing = tmp_path / "gone.txt"
    assert source_last_modified_iso(missing) is None


def test_query_cache_roundtrip() -> None:
    from local_rag.index.types import SearchResult

    cache = HybridQueryCache(maxsize=8)
    key = cache.make_key(embedding_model="m1", query="security", top_k=5, where=None)
    hits = [
        SearchResult(
            document="policy",
            source="a.pdf",
            doc_type="pdf",
            page=1,
            vector_score=0.9,
        )
    ]
    cache.set(key, hits)
    restored = cache.get(key)
    assert restored is not None
    assert restored[0].document == "policy"


def test_count_tokens_returns_positive_for_text() -> None:
    assert count_tokens("security policy encryption") >= 1


def test_trim_results_to_token_budget_keeps_top_hit() -> None:
    formatter = XmlDelimitedFormatter()
    rows = [
        _Result("short"),
        _Result("x" * 5000, score=0.5),
    ]
    trimmed = trim_results_to_token_budget(rows, formatter=formatter, max_tokens=200)
    assert len(trimmed) >= 1


def test_query_cache_enabled_by_default_in_auto_mode() -> None:
    assert query_cache_enabled() is True


def test_default_max_context_tokens_positive() -> None:
    assert default_max_context_tokens() >= 512
