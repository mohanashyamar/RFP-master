from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from nexus_rag.client import NexusClient
from nexus_rag.retry import RetryConfig
from nexus_rag.transport import SyncTransport


def json_response(status: int, payload: object, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, json=payload, headers=headers or {})


@pytest.fixture
def mock_client() -> Callable[..., NexusClient]:
    def factory(handler: Callable[[httpx.Request], httpx.Response], **kwargs: object) -> NexusClient:
        transport = httpx.MockTransport(handler)
        http_client = httpx.Client(transport=transport, base_url="http://nexus.test")
        defaults = {
            "base_url": "http://nexus.test",
            "api_key": "test-key",
            "org_id": "default",
            "max_retries": 2,
            "http_client": http_client,
        }
        defaults.update(kwargs)
        client = NexusClient(**defaults)  # type: ignore[arg-type]
        client._transport.retry = RetryConfig(max_retries=int(defaults["max_retries"]), backoff_base=0.0, jitter=0.0)
        return client

    return factory


@pytest.fixture
def sync_transport() -> Callable[..., SyncTransport]:
    def factory(handler: Callable[[httpx.Request], httpx.Response], **kwargs: object) -> SyncTransport:
        http_client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://nexus.test")
        transport = SyncTransport(
            base_url="http://nexus.test",
            api_key="test-key",
            org_id="default",
            retry=RetryConfig(max_retries=2, backoff_base=0.0, jitter=0.0),
            client=http_client,
        )
        return transport

    return factory


def request_json(request: httpx.Request) -> object:
    if not request.content:
        return None
    return json.loads(request.content.decode("utf-8"))
