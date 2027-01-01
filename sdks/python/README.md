# nexus-rag

Official Python SDK for the [Nexus RAG Platform](../../README.md) HTTP API.

The package is publish-ready (`nexus-rag` 0.1.0) and is not published to PyPI from this repository.

## Install (from this repo)

```bash
pip install -e ./sdks/python
```

## Quickstart

```python
from nexus_rag import NexusClient

with NexusClient(base_url="http://localhost:8000", api_key="YOUR_KEY", org_id="default") as client:
    client.ingest_and_wait("proposals", ["handbook.md"])
    answer = client.ask("proposals", "What does the handbook cover?")
    print(answer.answer)
    print(answer.citations)
```

Auth uses `X-API-Key` or `Authorization: Bearer <jwt>`. Project routes also send `X-Org-Id`.

See [docs/quickstart.md](../../docs/quickstart.md) for the full 5-minute path, including API key creation and MCP setup.

## Clients

- `NexusClient` — synchronous (`httpx.Client`)
- `AsyncNexusClient` — asynchronous (`httpx.AsyncClient`)

Both retry HTTP 429 and 502/503/504 with exponential backoff. GET/HEAD/PUT/DELETE also retry HTTP 500.

## Tests

```bash
pip install -e "./sdks/python[dev]"
pytest -q sdks/python/tests
```

Contract tests skip automatically when `GET /api/health/live` is not reachable. Point them at a running API with `NEXUS_BASE_URL` (default `http://localhost:8000`).

## License

Same license as the Nexus RAG Platform repository.
