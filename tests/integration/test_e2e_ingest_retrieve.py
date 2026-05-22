"""
Opt-in E2E: ingest a real document then retrieve (requires Chroma + embedding model).

Set LOCAL_RAG_DEV_MODE=1 to run; skipped by default on CI and laptops without models.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("LOCAL_RAG_DEV_MODE") != "1",
    reason="E2E requires LOCAL_RAG_DEV_MODE=1 and a local embedding model",
)


def test_ingest_then_retrieve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_dir = tmp_path / "chroma"
    collection = "e2e_kb"
    monkeypatch.setenv("VECTOR_DB_PATH", str(db_dir))
    monkeypatch.setenv("COLLECTION_NAME", collection)
    monkeypatch.setenv("LOCAL_RAG_DEV_MODE", "1")

    doc = tmp_path / "support.txt"
    doc.write_text(
        "Our company offers 24/7 customer support via phone and email.",
        encoding="utf-8",
    )

    from local_rag.ingest.pipeline import IngestPipeline

    IngestPipeline.from_env().run([doc], clean_first=True)

    from local_rag.engine import RetrievalEngine

    engine = RetrievalEngine.from_env()
    assert engine.bootstrap()
    outcome = engine.search(query="Do you offer customer support?", max_results=3)

    assert outcome.status == "ok"
    assert outcome.results
    assert "support" in outcome.results[0].document.lower()
