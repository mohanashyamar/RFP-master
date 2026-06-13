"""Regression: negative-answer anchor markdown chunks for retrieval."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.ingest import parse_files


def test_negative_anchors_md_parses_question_answer_chunks() -> None:
    path = (
        Path(__file__).resolve().parents[1]
        / "projects"
        / "proposals"
        / "uploads"
        / "proposals-kb-negative-anchors.md"
    )
    if not path.is_file():
        pytest.skip("proposals-kb-negative-anchors.md not present in example uploads")
    chunks = list(parse_files.parse_file(str(path)))
    bodies = [text for text, _meta in chunks if "generative AI" in text or "PCI" in text]
    assert bodies, "expected at least one chunk mentioning AI or PCI"
    combined = "\n".join(bodies)
    assert "Answer: No" in combined or "Answer: No." in combined
