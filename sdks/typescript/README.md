# @nexus-rag/sdk

Official TypeScript SDK for the Nexus RAG Platform HTTP API. ESM, native `fetch`, Node 18+ and browsers.

This package is publish-ready (`0.1.0`) and is not published to npm from this repository.

## Install (from this repo)

```bash
cd sdks/typescript
npm install
npm run build
```

## Quickstart

```ts
import { NexusClient } from "@nexus-rag/sdk";

const client = new NexusClient({ baseUrl: "http://localhost:8000", apiKey: "YOUR_KEY", orgId: "default" });
await client.ingestAndWait("proposals", [{ name: "handbook.md", data: "# Handbook" }]);
const answer = await client.ask("proposals", "What does the handbook cover?");
console.log(answer.answer, answer.citations);
```

Auth uses `X-API-Key` or `Authorization: Bearer <jwt>`. Project routes also send `X-Org-Id`.

See [docs/quickstart.md](../../docs/quickstart.md) for the 5-minute path, API keys, and MCP setup.

## Tests

```bash
npm test
```

Contract tests skip automatically when `GET /api/health/live` is not reachable.

## License

Same license as the Nexus RAG Platform repository.
