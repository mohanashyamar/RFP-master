"""HyDE query variant mode appends hypothetical passage."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.vectorstore import expand_query_for_search


def test_hyde_adds_hypothetical_variant() -> None:
    with patch(
        "local_rag.llm.generate_hyde_passage",
        return_value="We maintain SOC 2 Type II certification annually.",
    ):
        result = expand_query_for_search("SOC 2 certification", mode="hyde")
    assert "SOC 2 certification" in result.search_variants
    assert any("SOC 2 Type II" in v for v in result.search_variants)
