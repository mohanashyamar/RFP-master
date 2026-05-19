"""LLM context compilation respects character budget."""

from __future__ import annotations

from types import SimpleNamespace

from local_rag.formatting.xml_delimited import compile_xml_context


def test_compile_xml_context_trims_to_budget() -> None:
    chunks = [
        SimpleNamespace(
            document="x" * 2000,
            source=f"f{i}.pdf",
            page="1",
            rerank_score=1.0 - i * 0.1,
        )
        for i in range(8)
    ]
    out = compile_xml_context(chunks, max_context_chars=2500)
    assert len(out) <= 2600
