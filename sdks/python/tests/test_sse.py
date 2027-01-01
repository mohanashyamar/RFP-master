from __future__ import annotations

import httpx
import pytest

from nexus_rag.errors import NexusStreamError
from nexus_rag.sse import iter_sse_events


def test_iter_sse_skips_keepalive_and_parses_tokens():
    lines = [
        ": keepalive",
        "",
        'data: {"type":"token","text":"Hello"}',
        "",
        'data: {"type":"done","answer":"Hello","sources":["a.md"],"results":[]}',
        "",
    ]
    events = list(iter_sse_events(iter(lines)))
    assert events[0].type == "token"
    assert events[0].text == "Hello"
    assert events[1].type == "done"
    assert events[1].answer == "Hello"


def test_iter_sse_raises_on_error_event():
    lines = ['data: {"type":"error","error":"Generation failed."}', ""]
    with pytest.raises(NexusStreamError, match="Generation failed"):
        list(iter_sse_events(iter(lines)))


def test_ask_stream(mock_client):
    body = (
        'data: {"type":"token","text":"Hi"}\n\n'
        'data: {"type":"done","answer":"Hi","sources":[],"results":[],"question":"q","status":"ok"}\n\n'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/projects/handbook/generate/stream"
        return httpx.Response(200, text=body, headers={"Content-Type": "text/event-stream"})

    events = list(mock_client(handler).ask_stream("handbook", "q"))
    assert [event.type for event in events] == ["token", "done"]
