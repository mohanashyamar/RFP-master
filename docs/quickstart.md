# 5-minute developer quickstart

This path uses the Nexus RAG Platform HTTP API and the official SDKs. The platform is a general-purpose RAG framework. Interactive OpenAPI docs are at [http://localhost:8000/docs](http://localhost:8000/docs) when the API is running in dev mode (`/openapi.json`, `/redoc`).

Models must already be on disk. Keep `HF_HUB_OFFLINE=1` and `ALLOW_MODEL_AUTO_DOWNLOAD=false`. The default embedding model is `BAAI/bge-m3`. The stack will not download weights for you.

## 1. Run the stack locally

Requires Docker and Python 3.11+.

```bash
bash setup.sh
```

Or, after the first setup:

```bash
make dev
```

Default URLs:

| Service | URL |
|---|---|
| API | http://localhost:8000 |
| OpenAPI docs | http://localhost:8000/docs |
| UI | http://localhost:8080 |
| MCP gateway | http://localhost:8081/mcp |

Wait until `GET http://localhost:8000/api/health/live` returns `{"status":"ok"}`. Readiness is `GET /api/health/ready`.

## 2. Create an API key

**Local env key (dev):** set a platform or org-scoped key in `.env` before starting the API:

```bash
SMARTD_API_KEYS={"dev-local":["default"]}
```

Send it as `X-API-Key: dev-local`. Org-scoped keys cannot call the legacy `/api/search` and `/api/generate` routes; use the project or organization routes below.

**Postgres-backed key (RaaS / `make dev`):**

1. Sign in at http://localhost:8080/login
2. Open **Assistants and API** for the organization (`/app/orgs/<org_id>/connect`)
3. Create a personal MCP/API key and copy the secret once

Or, with a JWT from `POST /api/auth/login`:

```bash
# Org admin key (admin JWT or admin API key)
curl -s -X POST http://localhost:8000/api/organizations/default/api-keys \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"label":"sdk-quickstart","role":"member"}'
```

Personal keys (`POST /api/organizations/{org_id}/my-api-keys`) require a JWT, not an API key.

## 3. Ingest a document and ask a question

Install the SDKs from this repository (they are not published to PyPI or npm):

```bash
pip install -e ./sdks/python
cd sdks/typescript && npm install && npm run build
```

Use an existing project id from your workspace (for example `proposals` or `demo`) and your org id (`default` in the sample workspace).

### Python (under 10 lines)

```python
from nexus_rag import NexusClient

with NexusClient(base_url="http://localhost:8000", api_key="dev-local", org_id="default") as client:
    client.ingest_and_wait("proposals", ["handbook.md"])
    answer = client.ask("proposals", "What does the handbook cover?")
    print(answer.answer)
    print(answer.citations)
```

### TypeScript (under 10 lines)

```ts
import { NexusClient } from "@nexus-rag/sdk";

const client = new NexusClient({ baseUrl: "http://localhost:8000", apiKey: "dev-local", orgId: "default" });
await client.ingestAndWait("proposals", [{ name: "handbook.md", data: "# Handbook\nRecords are kept 7 years." }]);
const answer = await client.ask("proposals", "What does the handbook cover?");
console.log(answer.answer, answer.citations);
```

`ingest_and_wait` / `ingestAndWait` upload to `POST /api/projects/{project_id}/ingest/upload`, start `POST .../ingest/start`, and poll `GET .../ingest/job`. Answers come from `POST /api/projects/{project_id}/generate`. Citations are the retrieved `results` (chunk id, source, page) plus `sources`.

Search without generation: `client.search("proposals", "retention", filters={"filter_source": "handbook.md"})`.

Streaming: `client.ask_stream(...)` reads the SSE feed from `POST .../generate/stream` (`token`, then `done`).

## 4. MCP setup (existing gateway)

The MCP gateway speaks **streamable HTTP only** at `http://localhost:8081/mcp`. Send `X-API-Key` and `X-Org-Id`. The API can export Cursor config from `GET /api/mcp/cursor-config`.

### Cursor

`.cursor/mcp.json` (or Cursor Settings → MCP):

```json
{
  "mcpServers": {
    "Nexus RAG Platform — Test": {
      "url": "http://localhost:8081/mcp",
      "headers": {
        "X-API-Key": "dev-local",
        "X-Org-Id": "default"
      }
    }
  }
}
```

### Claude Desktop

Claude Desktop rejects URL-only remote servers. Use the repo’s `mcp-remote` bridge (same shape as `build_claude_desktop_mcp_snippet`):

```json
{
  "mcpServers": {
    "smartd-default": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote@0.1.17",
        "http://localhost:8081/mcp",
        "--allow-http",
        "--header",
        "X-Org-Id:default",
        "--header",
        "X-API-Key:${SMARTD_API_KEY}"
      ],
      "env": {
        "SMARTD_API_KEY": "dev-local"
      }
    }
  }
}
```

### LangGraph / LangChain

Point an MCP client at the same gateway. Example with LangChain MCP adapters:

```python
from langchain_mcp_adapters.client import MultiServerMCPClient

client = MultiServerMCPClient({
    "nexus": {
        "transport": "streamable_http",
        "url": "http://localhost:8081/mcp",
        "headers": {"X-API-Key": "dev-local", "X-Org-Id": "default"},
    }
})
tools = await client.get_tools()
```

Use those tools in a LangGraph agent. Retrieval tools on the gateway include `search_org_knowledge` and `get_org_knowledge_base_status`.

## 5. SDK contract checks

```bash
# Unit tests (mocked HTTP)
pip install -e "./sdks/python[dev]"
pytest -q sdks/python/tests
cd sdks/typescript && npm test

# Live contract tests skip automatically if the API is down
NEXUS_BASE_URL=http://localhost:8000 pytest -q sdks/python/tests/contract

# Fail if SDK operations drift from OpenAPI
python scripts/sdk/check_openapi_drift.py --url http://localhost:8000
```

## Auth cheat sheet

| Credential | Header |
|---|---|
| API key | `X-API-Key: <secret>` |
| JWT access token | `Authorization: Bearer <token>` |
| Organization (project routes) | `X-Org-Id: <org_id>` |

Prefer `/api/projects/{project_id}/search|generate` or `/api/organizations/{org_id}/search|generate`. `/api/v1/health` and `/api/v1/status` alias the authenticated health routes.
