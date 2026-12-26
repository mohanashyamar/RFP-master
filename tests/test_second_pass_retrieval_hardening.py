"""Regression tests for second-pass retrieval, query, and cross-layer hardening fixes."""

from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest


def test_p1_1_project_generate_offloads_blocking_retrieval() -> None:
    """project_generate offloads agentic retrieval and streaming retrieval off the event loop."""
    src = Path("api/services/project_generate.py").read_text(encoding="utf-8")
    assert "asyncio.to_thread" in src
    assert "run_blocking_with_keepalive" in src


def test_p1_2_streaming_pii_redactor_no_bisect_and_bounded_buffer() -> None:
    """StreamingPiiRedactor never bisects space-separated PII and bounds non-whitespace buffers."""
    from local_rag.security.stream_pii import StreamingPiiRedactor

    redactor = StreamingPiiRedactor(enabled=True, holdback_chars=32, max_buffer_chars=128)
    # Feed a space-separated credit card split across chunks right around the holdback boundary
    tokens = [
        "Customer payment card is ",
        "4532 ",
        "0151 ",
        "1283 ",
        "0366 ",
        "and we need to confirm the billing address right now. ",
        "Thank you for waiting.",
    ]
    out = "".join(redactor.feed(t) for t in tokens) + redactor.flush()
    assert "4532" not in out
    assert "0366" not in out

    # Non-whitespace stream (e.g. minified JSON / CJK) must emit before growing unboundedly
    redactor2 = StreamingPiiRedactor(enabled=True, holdback_chars=16, max_buffer_chars=64)
    emitted_during_feed = ""
    for _ in range(10):
        emitted_during_feed += redactor2.feed("a" * 20)
    assert len(emitted_during_feed) > 0
    assert len(redactor2._buf) < 64


def test_p1_3_extractive_streaming_sanitizes_before_token_frame() -> None:
    """Extractive streaming must run sanitize_generation_answer before yielding token frames."""
    src = Path("api/services/project_generate.py").read_text(encoding="utf-8")
    idx_san = src.index("safe_extractive = sanitize_generation_answer(extractive)")
    idx_tok = src.index("'text': safe_extractive", idx_san)
    assert idx_san < idx_tok


def test_p1_4_and_cross_layer_3_chroma_or_contains_and_case_insensitivity() -> None:
    """$contains inside $or must preserve OR semantics and match case-insensitively across Chroma & BM25."""
    from local_rag.index.bm25_store import _metadata_matches_where
    from local_rag.index.filters_chroma import (
        matches_contains_post_filters,
        split_chroma_contains_filters,
    )

    where = {
        "$or": [
            {"absent_in": {"$contains": "Vendor B"}},
            {"type": {"$eq": "policy"}},
        ]
    }
    cleaned, post = split_chroma_contains_filters(where)
    assert cleaned is None
    assert len(post) == 1
    # Matches via second $or branch even when absent_in does not contain Vendor B
    assert matches_contains_post_filters({"absent_in": "Vendor A", "type": "policy"}, post) is True
    # Matches via first $or branch case-insensitively
    assert matches_contains_post_filters({"absent_in": "Vendor A, vendor b", "type": "faq"}, post) is True
    # Fails when neither branch matches (and rejects partial token match)
    assert matches_contains_post_filters({"absent_in": "Vendor B extra", "type": "faq"}, post) is False

    # BM25 matches the same case-insensitive member semantics and rejects partial token
    assert _metadata_matches_where({"absent_in": "Vendor A, vendor b"}, {"absent_in": {"$contains": "Vendor B"}}) is True
    assert _metadata_matches_where({"absent_in": "Vendor B extra"}, {"absent_in": {"$contains": "Vendor B"}}) is False


@pytest.mark.anyio
async def test_p1_5_and_p2_6_llm_stream_usage_and_no_space_sse() -> None:
    """_iter_openai_sse_deltas handles data:{...} without space and captures token usage."""
    from local_rag.llm import _iter_openai_sse_deltas

    class FakeResp:
        async def aiter_lines(self):
            yield 'data:{"choices":[{"delta":{"content":"Hello"}}]}'
            yield 'data: {"choices":[{"delta":{"content":" world"}}]}'
            yield 'data:{"choices":[],"usage":{"prompt_tokens":12,"completion_tokens":5}}'
            yield "data:[DONE]"

    usage_out: dict[str, int | None] = {"input_tokens": None, "output_tokens": None}
    parts = [tok async for tok in _iter_openai_sse_deltas(FakeResp(), usage_out=usage_out)]  # type: ignore[arg-type]
    assert "".join(parts) == "Hello world"
    assert usage_out == {"input_tokens": 12, "output_tokens": 5}


@pytest.mark.anyio
async def test_p2_7_and_p1_5_openai_compat_stream_error_and_disconnect_metering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Upstream errors emit an OpenAI error event (not 'not found'), and disconnect still meters usage."""
    from api.services import openai_compat_stream

    scheduled: list[dict] = []
    monkeypatch.setattr(openai_compat_stream, "schedule_usage_event", lambda **kw: scheduled.append(kw))

    async def fake_err_stream(_pid, _req, request=None):
        yield 'data: {"type":"error","error":"LLM backend 502"}\n\n'

    monkeypatch.setattr(openai_compat_stream, "project_generate_event_stream", fake_err_stream)
    monkeypatch.setattr(openai_compat_stream, "scoped_openai_caller", lambda *a, **k: _NullCtx())

    ctx = {
        "canonical_model": "rag:proj-1",
        "project_id": "proj-1",
        "org_id": "org-1",
        "gen_req": MagicMock(),
        "prompt_text": "hello",
        "include_citations": True,
    }
    frames = [
        f async for f in openai_compat_stream.stream_openai_rag_completion(ctx, MagicMock())
    ]
    error_frames = [f for f in frames if '"error"' in f]
    assert len(error_frames) == 1
    assert "Information not found" not in "".join(frames)
    assert len(scheduled) == 1


class _NullCtx:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_p2_8_http_retry_respects_retry_after_and_closes_clients(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """http_retry parses Retry-After (seconds & HTTP-date) on 429/503 and closes pooled clients."""
    from local_rag import http_retry

    r429 = httpx.Response(429, headers={"Retry-After": "3"})
    assert http_retry._retry_delay(r429, attempt=0, base_delay=0.25) == 3.0

    r429_capped = httpx.Response(429, headers={"Retry-After": "999"})
    assert http_retry._retry_delay(r429_capped, attempt=0, base_delay=0.25) == http_retry._MAX_RETRY_AFTER_SECONDS

    r502 = httpx.Response(502)
    assert http_retry._retry_delay(r502, attempt=1, base_delay=0.25) == 0.5

    # close_pooled_clients closes any cached sync client cleanly
    client = http_retry._pooled_sync_client(17.0)
    assert not client.is_closed
    http_retry.close_pooled_clients()
    assert client.is_closed


def test_cross_layer_1_2_4_embedding_default_sse_error_and_async_usage() -> None:
    """Verify docker-compose embedding alignment, SSE error schema, and schedule_usage_event on async routes."""
    compose = Path("docker-compose.yml").read_text(encoding="utf-8")
    assert "EMBEDDING_MODEL: ${EMBEDDING_MODEL:-BAAI/bge-m3}" in compose

    pg_src = Path("api/services/project_generate.py").read_text(encoding="utf-8")
    assert "'type': 'error'" in pg_src and "'error': msg" in pg_src

    for route_path in ("api/routes/search.py", "api/routes/org_query.py", "api/routes/generate.py"):
        src = Path(route_path).read_text(encoding="utf-8")
        assert "schedule_usage_event" in src
        assert "emit_usage_event" not in src
