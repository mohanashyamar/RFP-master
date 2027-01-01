from __future__ import annotations

import httpx
import pytest

from nexus_rag.aio import AsyncNexusClient
from nexus_rag.errors import NexusTimeoutError
from nexus_rag.retry import RetryConfig


@pytest.mark.asyncio
async def test_async_search_and_ask():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search"):
            return httpx.Response(
                200,
                json={"query": "q", "status": "ok", "total_found": 0, "results": [], "metadata": {}},
            )
        return httpx.Response(
            200,
            json={
                "question": "q",
                "answer": "A",
                "sources": ["doc.md"],
                "results": [],
                "status": "ok",
                "metadata": {},
            },
        )

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://nexus.test")
    client = AsyncNexusClient(
        base_url="http://nexus.test",
        api_key="k",
        org_id="default",
        http_client=http_client,
        max_retries=0,
    )
    client._transport.retry = RetryConfig(max_retries=0, backoff_base=0.0, jitter=0.0)
    result = await client.search("handbook", "q")
    answer = await client.ask("handbook", "q")
    await client.aclose()
    assert result.status == "ok"
    assert answer.citations[0].source == "doc.md"


@pytest.mark.asyncio
async def test_async_wait_for_ingest_times_out():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"running": True, "status": "running"})

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://nexus.test")
    client = AsyncNexusClient(
        base_url="http://nexus.test",
        api_key="k",
        org_id="default",
        http_client=http_client,
        max_retries=0,
    )
    client._transport.retry = RetryConfig(max_retries=0, backoff_base=0.0, jitter=0.0)
    with pytest.raises(NexusTimeoutError, match="did not finish"):
        await client.wait_for_ingest("handbook", timeout=0.05, poll_interval=0.01)
    await client.aclose()
