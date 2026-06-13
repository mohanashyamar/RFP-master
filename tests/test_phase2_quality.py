"""Phase 2 quality and reliability tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from local_rag.eval.metrics import recall_at_k, row_passes
from local_rag.feedback.store import record_feedback
from local_rag.generation.grounding import apply_grounding_check, groundedness_ratio
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome


def _outcome(*, status: str = "ok", documents: list[str] | None = None) -> RetrievalOutcome:
    from local_rag.index.types import SearchResult

    results = [
        SearchResult(
            document=text,
            source="doc.pdf",
            doc_type="pdf",
            page=1,
            vector_score=0.9,
            rerank_score=0.8,
        )
        for text in (documents or ["ISO 27001 certification details"])
    ]
    return RetrievalOutcome(
        status=status,
        message="",
        results=results,
        metadata=RetrievalMetadata(
            1, 0, len(results), len(results), 1, 1.0, 1.0, 2.0, 0.8, False,
            skipped_large_corpus=False,
        ),
    )


def test_row_passes_expected_substrings() -> None:
    outcome = _outcome(documents=["We maintain ISO 27001 and CMMI level 3"])
    row = {"query": "certs", "expected_substrings": ["ISO 27001", "CMMI"]}
    assert row_passes(outcome, row, top_k=5) is True


def test_recall_at_k() -> None:
    rows = [{"expected_substrings": ["ISO 27001"]}, {"expected_substrings": ["missing"]}]
    outcomes = [
        _outcome(documents=["ISO 27001"]),
        _outcome(documents=["unrelated"]),
    ]
    assert recall_at_k(rows, outcomes, top_k=5) == pytest.approx(0.5)


def test_record_feedback_writes_jsonl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDBACK_STORE_ENABLED", "1")
    monkeypatch.setattr("local_rag.feedback.store._feedback_path", lambda: tmp_path / "feedback.jsonl")
    stored = record_feedback(rating=1, query="security policy", project_id="proposals")
    assert stored["stored"] is True
    lines = (tmp_path / "feedback.jsonl").read_text(encoding="utf-8").strip().splitlines()
    payload = json.loads(lines[0])
    assert payload["rating"] == 1
    assert payload["project_id"] == "proposals"


def test_grounding_check_appends_note_when_ungrounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROUNDING_CHECK_ENABLED", "1")
    answer, grounded = apply_grounding_check(
        "completely unrelated invented content",
        "security policy encryption standards",
    )
    assert grounded is False
    assert "may not be fully grounded" in answer


def test_groundedness_ratio() -> None:
    ratio = groundedness_ratio("security policy details", "security policy encryption")
    assert ratio > 0.0


def test_retrieval_metadata_payload_includes_skipped_large_corpus() -> None:
    from api.services.retrieval_metadata import retrieval_metadata_payload

    meta = RetrievalMetadata(
        1, 0, 1, 1, 1, 1.0, 1.0, 2.0, 0.8, False,
        skipped_large_corpus=True,
    )
    payload = retrieval_metadata_payload(meta)
    assert payload["skipped_large_corpus"] is True
