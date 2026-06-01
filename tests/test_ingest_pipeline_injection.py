"""IngestPipeline applies RAGContext config before build_database runs."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

from local_rag import config
from local_rag.core.config_builder import from_values
from local_rag.config import PROJECT_ROOT
from local_rag.core.context import RAGContext
from local_rag.index.backend import ChromaBm25Backend
from local_rag.ingest.pipeline import IngestPipeline
from local_rag.ingest.types import IngestResult
from local_rag.providers.llm.openai_compat import OpenAICompatLLM
from local_rag.providers.reranker.http_cross_encoder import HttpCrossEncoderReranker


def test_ingest_run_applies_ctx_chunk_size_to_config(tmp_path: Path) -> None:
    base = from_values({}, PROJECT_ROOT)
    custom = replace(base, ingest=replace(base.ingest, chunk_size_tokens=999))
    ctx = RAGContext(
        config=custom,
        index_backend=ChromaBm25Backend(),
        reranker=HttpCrossEncoderReranker("BAAI/bge-reranker-v2-m3"),
        llm=OpenAICompatLLM(),
    )
    captured: dict[str, int] = {}

    def _fake_build(files, *, clean_first=False, formats=None, ctx=None, on_progress=None, **kwargs):
        captured["chunk_size"] = config.INGEST_CHUNK_SIZE_TOKENS
        return IngestResult(added=0, deleted=0, unchanged=0)

    with patch("local_rag.org.isolation.require_org_id"):
        with patch("local_rag.ingest.build_db.build_database", side_effect=_fake_build):
            IngestPipeline.from_context(ctx).run([str(tmp_path / "none.txt")], clean_first=False)
    assert captured["chunk_size"] == 999
