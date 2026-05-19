# MCP Server Guide

The MCP server exposes the local RFP retrieval engine as tools for Claude Desktop or another MCP-compatible client.

The MCP server does not maintain its own retrieval implementation. It calls the shared `core/` modules used by the REST API.

## Entry Point

**Claude Desktop (production path)** — add `mcp_server/server.py` to `claude_desktop_config.json` (see below). Claude spawns the server over stdio; do not rely on `app.py`’s MCP child for that connection.

Run standalone (preload + stdio, for Claude or debugging):

```bat
python app.py bridge
```

Dev stack (API + UIs) without a duplicate MCP child (recommended when using Claude Desktop):

```bat
python app.py start --no-mcp
```

`app.py start` with MCP enabled only preloads models in a subprocess; if that process exits, it no longer stops the API/UIs. Claude still needs its own config entry pointing at `mcp_server/server.py`.

## Tools

### search_rfp_knowledge

Searches the local knowledge base for passages relevant to an RFP question or topic.

Pipeline:

1. Generate query variants (configurable minimal vs full).
2. Run dense ChromaDB search and BM25 per variant; merge with weighted reciprocal rank fusion; deduplicate; cap pool size.
3. Rerank all candidates in the pool (provider-specific: local CrossEncoder, generative reranker, TIR, Gemini, Jina).
4. Apply confidence threshold and optional rescue retrieval (`core/retrieval.py`).
5. Return XML-formatted context with source metadata.

Arguments:

```text
query: string
max_results: integer, default 5, capped at 8
```

Return format:

```text
Retrieved 5 passage(s) for 'query'
<rfp_reference_materials>
  <document index="1" source="example.xlsx" page="1">
    Retrieved content
  </document>
</rfp_reference_materials>
```

### get_knowledge_base_status

Returns readiness, chunk count, indexed source documents, embedding model, log path, and database path.

## Claude Desktop Configuration

Add an MCP server entry to `claude_desktop_config.json`.

Example:

```json
{
  "mcpServers": {
    "rfp-knowledge-base": {
      "type": "stdio",
      "command": "D:\\Workspace\\RFP-master\\.venv\\Scripts\\python.exe",
      "args": [
        "D:\\Workspace\\RFP-master\\mcp_server\\server.py"
      ]
    }
  }
}
```

Use absolute paths that match your local checkout.

## Security

See [SECURITY_DEPLOYMENT.md](SECURITY_DEPLOYMENT.md) for disk encryption, optional `RFP_DB_ENCRYPTION_KEY`, and MCP production settings.

### Config integrity

- Verify Claude Desktop / `.mcp.json` points to your intended `python` and `mcp_server/server.py` (absolute paths).
- Restrict write access to MCP config on shared machines to prevent supply-chain hijack.
- After releases, optionally compare a hash of `mcp_server/server.py` against a known-good value.

### Data flow to Claude

- Transport: **stdio** only (no HTTP MCP in production).
- Tool results include retrieved RFP text — transmitted to **Anthropic Claude (cloud)** as part of normal RAG.
- With default settings (`MCP_REQUIRE_LOCAL_INFERENCE=true`, `CLOUD_INFERENCE_ENABLED=false`), query encoding and reranking stay **local**; only the final passages cross the Claude boundary.

### MCP tools (least privilege)

| Tool | Purpose |
|------|---------|
| `search_rfp_knowledge` | Retrieval only |
| `get_knowledge_base_status` | Inventory / readiness |
| `reload_rfp_vectorstore_from_disk` | Rebind after unusual manual DB edits |

There are **no** ingest or wipe tools over MCP. Index changes use CLI ingest (`ingestor/build_db.py`).

### Retrieval audit

When `RETRIEVAL_AUDIT_ENABLED=true`, each search writes one JSON line to `logs/retrieval_audit.jsonl` (query hash, status, source filenames, scores — not full chunk bodies).

## Operational Notes

- Upload files in the Knowledge Base UI and run ingest from the UI before starting the MCP server.
- Restart the MCP server after rebuilding the index.
- First startup may take longer if embedding or reranker models are not already cached.
- MCP stdout must remain reserved for JSON-RPC messages.

## Logging

The MCP server uses the centralized logger in `core/logger.py`.

- Terminal logs are written to stderr.
- Persistent logs are written to `logs/app.log`.
- There is no separate MCP-specific log file.

This avoids corrupting MCP protocol output while preserving the same operational log stream used by the REST API and ingestion pipeline.

Each `search_rfp_knowledge` call logs `SEARCH called | query='...'` and either `SEARCH [NOT_FOUND] score=... threshold=...` or `SEARCH done`. When `RETRIEVAL_LOG_NO_MATCH_CANDIDATES=true` in `.env` (or Settings), `core/retrieval.py` also logs `RETRIEVAL no_match forensics` plus the top reranked candidates (source, scores, truncated text) so you can see what almost matched without lowering the confidence threshold.

## Client Behavior

The MCP server includes tool instructions that tell the connected assistant to search the knowledge base for RFP, proposal, tender, bid, questionnaire, procurement, and similar content.

The client should cite retrieved sources and avoid unsupported claims. Final answer generation still happens in the connected assistant, not inside this Python server.
