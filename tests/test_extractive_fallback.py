"""Tests for grounded extractive fallback when no external LLM is configured."""

from __future__ import annotations

import asyncio

from local_rag.generation.extractive import (
    NO_MATCH_ANSWER,
    NOT_IN_RETRIEVED_ANSWER,
    synthesize_extractive_answer,
)
from local_rag.index.types import SearchResult
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.workspace.scoped_generate import (
    ScopedGenerateContext,
    ScopedGeneratePlan,
    finalize_scoped_answer,
    stream_scoped_answer,
)
from local_rag.workspace.scoped_search import ScopedSearchOutcome, ScopedSearchSummary


def _make_hit(document: str, source: str, score: float = 0.8) -> SearchResult:
    return SearchResult(
        document=document,
        source=source,
        doc_type="MD",
        page=1,
        vector_score=score,
    )


def _lumen_demo_hits() -> list[SearchResult]:
    return [
        _make_hit(
            "# Lumen Sample Company handbook\n"
            "This file is synthetic sample content for the RAG Studio demo. It is not a client document.\n"
            "Lumen Sample Company builds a fictional desk lamp called the Lumen Arc.\n"
            "Support hours are Monday to Friday, 09:00 to 17:00 UTC.\n"
            "The support contact is support@lumen-sample.example.\n"
            "The sample office is in Pune. Visitors should ask about support hours or the Lumen Arc warranty.",
            "lumen-handbook.md",
            0.85,
        ),
        _make_hit(
            "# Lumen Sample security FAQ\n"
            "This file is synthetic sample content for the RAG Studio demo. It is not a client document.\n"
            "Sample documents in this demo workspace are stored only for product evaluation.\n"
            "The demo does not contain customer proposals, contracts, or personal records.\n"
            "A cited answer should point back to one of these sample files.",
            "lumen-security-faq.md",
            0.78,
        ),
        _make_hit(
            "# Lumen Arc product guide\n"
            "This file is synthetic sample content for the RAG Studio demo. It is not a client document.\n"
            "The Lumen Arc lamp has three brightness levels: low, medium, and high.\n"
            "The warranty lasts 24 months from the purchase date.\n"
            "Replacement shades are available in white and graphite.\n"
            "To reset the lamp, hold the power button for 8 seconds.",
            "lumen-product-guide.md",
            0.74,
        ),
    ]


def test_extractive_answer_selects_relevant_facts_with_citations() -> None:
    hits = [
        _make_hit(
            "Orion Launch Plan\n\n"
            "The Orion satellite launch window opens on 14 March 2027 at the Sriharikota launch site. "
            "The Orion mission lead is Priya Raman, and the backup launch date is 21 March 2027.",
            "orion-launch-plan.txt",
            0.91,
        ),
        _make_hit(
            "# Lumen Sample security FAQ\n"
            "Sample documents in this demo workspace are stored only for product evaluation.",
            "lumen-security-faq.md",
            0.22,
        ),
    ]
    answer = synthesize_extractive_answer(
        "When does the Orion launch window open and who is the mission lead?",
        hits,
    )
    assert "14 March 2027" in answer
    assert "Priya Raman" in answer
    assert "[orion-launch-plan.txt]" in answer
    assert "Orion Launch Plan." not in answer
    assert "GENERATION NOT CONFIGURED" not in answer
    assert "kb.project.yaml" not in answer
    assert "Claude" not in answer


def test_extractive_answer_prefers_direct_product_sentences_over_unrelated_support_info() -> None:
    answer = synthesize_extractive_answer(
        "What is the Lumen Arc product?",
        _lumen_demo_hits(),
    )
    assert "Lumen Arc" in answer
    assert "[lumen-handbook.md]" in answer or "[lumen-product-guide.md]" in answer
    assert "support@lumen-sample.example" not in answer
    assert "09:00 to 17:00" not in answer


def test_extractive_answer_prefers_warranty_sentence() -> None:
    answer = synthesize_extractive_answer(
        "How long is the Lumen Arc warranty?",
        _lumen_demo_hits(),
    )
    assert "24 months" in answer
    assert "[lumen-product-guide.md]" in answer
    assert "support@lumen-sample.example" not in answer


def test_extractive_answer_declines_unanswered_security_certifications_question() -> None:
    answer = synthesize_extractive_answer(
        "What security certifications does Lumen have?",
        _lumen_demo_hits(),
    )
    assert answer == NOT_IN_RETRIEVED_ANSWER
    assert "Lumen Arc" not in answer
    assert "support@lumen-sample.example" not in answer
    assert "09:00 to 17:00" not in answer


def test_extractive_answer_declines_unanswered_refund_policy_question() -> None:
    answer = synthesize_extractive_answer(
        "What is the Lumen Arc refund policy?",
        _lumen_demo_hits(),
    )
    assert answer == NOT_IN_RETRIEVED_ANSWER


def test_stream_scoped_answer_uses_extractive_fallback_when_disabled() -> None:
    hits = [
        _make_hit(
            "# Lumen Security FAQ\n"
            "Sample documents in this demo workspace are stored only for product evaluation. "
            "A cited answer should point back to one of these sample files.",
            "lumen-security-faq.md",
            0.75,
        )
    ]
    plan = ScopedGeneratePlan("scope", "rag-studio-demo", "rag-studio-demo", "Sample handbook", ["rag-studio-demo"])
    search = ScopedSearchOutcome(
        status="ok",
        message="",
        hits=[],
        project_ids=["rag-studio-demo"],
        summary=ScopedSearchSummary(1, 1, 0, 0),
    )
    retrieval = RetrievalOutcome(
        status="ok",
        message="ok",
        results=hits,
        metadata=RetrievalMetadata(1, 0, 1, 1, 1, 1.0, 1.0, 2.0, 0.75, False),
    )
    ctx = ScopedGenerateContext(
        plan=plan,
        search_outcome=search,
        retrieval_outcome=retrieval,
        ranked_results=retrieval.results,
        manifest={"project_id": "rag-studio-demo", "generation": {"enabled": False}},
    )

    async def _run() -> str:
        parts = []
        async for tok in stream_scoped_answer(ctx, question="Where are sample documents stored?"):
            parts.append(tok)
        return finalize_scoped_answer(parts, ctx)

    answer = asyncio.run(_run())
    assert "product evaluation" in answer
    assert "[lumen-security-faq.md]" in answer
    for forbidden in ("GENERATION NOT CONFIGURED", "kb.project.yaml", "search_org_knowledge", "Claude"):
        assert forbidden not in answer


def test_extractive_answer_handles_empty_results() -> None:
    assert synthesize_extractive_answer("anything", []) == NO_MATCH_ANSWER


def test_pgvector_dense_store_respects_scoped_runtime_snapshot() -> None:
    from local_rag.index.dense.pgvector_store import PgVectorDenseStore
    from local_rag.runtime_config.snapshot import RuntimeSnapshot, runtime_snapshot_context

    snap_a = RuntimeSnapshot(
        values={
            "COLLECTION_NAME": "org_alpha_kb",
            "EMBEDDING_MODEL": "BAAI/bge-small-en-v1.5",
        }
    )
    snap_b = RuntimeSnapshot(
        values={
            "COLLECTION_NAME": "org_beta_kb",
            "EMBEDDING_MODEL": "BAAI/bge-base-en-v1.5",
        }
    )
    with runtime_snapshot_context(snap_a):
        store_a = PgVectorDenseStore.from_runtime_config()
        assert store_a._collection == "org_alpha_kb"
        assert store_a._embedding_model == "BAAI/bge-small-en-v1.5"
    with runtime_snapshot_context(snap_b):
        store_b = PgVectorDenseStore.from_runtime_config()
        assert store_b._collection == "org_beta_kb"
        assert store_b._embedding_model == "BAAI/bge-base-en-v1.5"


def _demo_disclaimer_sentences() -> tuple[str, ...]:
    return (
        "Sample documents in this demo workspace are stored only for product evaluation.",
        "This file is synthetic sample content",
        "It is not a client document.",
        "The demo does not contain customer proposals",
        "A cited answer should point back",
    )


def test_extractive_answer_excludes_demo_boilerplate_for_product_question() -> None:
    # "product" in "product evaluation" must not pull the demo disclaimer into the answer.
    for question in ("What is the lumen product?", "What is the Lumen Arc product?"):
        answer = synthesize_extractive_answer(question, _lumen_demo_hits())
        assert "Lumen Arc" in answer, (question, answer)
        for disclaimer in _demo_disclaimer_sentences():
            assert disclaimer not in answer, (question, disclaimer, answer)


def test_extractive_answer_excludes_generic_disclaimers_and_legal_boilerplate() -> None:
    hits = _lumen_demo_hits() + [
        _make_hit(
            "Product notice\n"
            "The information in this document is provided for demonstration purposes only.\n"
            "These documents are dummy placeholder data.\n"
            "All rights reserved.",
            "notice.md",
            0.9,
        ),
        _make_hit(
            "The Lumen Arc product ships in two finishes, white and graphite.",
            "finishes.md",
            0.7,
        ),
    ]
    answer = synthesize_extractive_answer("What is the lumen product?", hits)
    assert "two finishes" in answer or "Lumen Arc" in answer
    for boilerplate in (
        "demonstration purposes only",
        "dummy placeholder data",
        "All rights reserved",
        "product evaluation",
    ):
        assert boilerplate not in answer, (boilerplate, answer)


def test_extractive_answer_keeps_boilerplate_when_question_is_about_sample_data() -> None:
    answer = synthesize_extractive_answer(
        "Are these sample documents real client documents?",
        _lumen_demo_hits(),
    )
    assert "not a client document" in answer
    assert answer != NOT_IN_RETRIEVED_ANSWER


def test_extractive_answer_declines_when_only_boilerplate_matches() -> None:
    hits = [
        _make_hit(
            "# Lumen Sample security FAQ\n"
            "Sample documents in this demo workspace are stored only for product evaluation.\n"
            "The demo does not contain customer proposals, contracts, or personal records.",
            "lumen-security-faq.md",
            0.8,
        )
    ]
    answer = synthesize_extractive_answer("What is the lumen product?", hits)
    assert answer == NOT_IN_RETRIEVED_ANSWER


def test_boilerplate_detector_leaves_subject_sentences_alone() -> None:
    from local_rag.generation.extractive import _is_boilerplate_sentence

    for sentence in (
        "The sample office is in Pune.",
        "Lumen Sample Company builds a fictional desk lamp called the Lumen Arc.",
        "Visitors should ask about support hours or the Lumen Arc warranty.",
        "The warranty lasts 24 months from the purchase date.",
        "The Lumen Arc lamp has three brightness levels: low, medium, and high.",
    ):
        assert not _is_boilerplate_sentence(sentence), sentence
    for sentence in _demo_disclaimer_sentences():
        assert _is_boilerplate_sentence(sentence), sentence
