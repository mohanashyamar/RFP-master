# Security deployment — vector DB and MCP

Operational controls for the production path: **Claude Desktop → MCP (stdio) → local Chroma/BM25**.

## Disk and folder access (required)

Chroma stores plaintext SQLite and segment files under `vector_db/` (or `vector_db_cloud/`). There is no built-in at-rest encryption in embedded Chroma.

1. Enable **BitLocker** (or equivalent full-volume encryption) on the drive that holds `vector_db/` and `knowledge_base/`.
2. Restrict **NTFS ACLs** on `vector_db/` to the account that runs MCP ingest and the MCP server.
3. Encrypt backups; do not copy `vector_db/` to unencrypted network shares.

## Optional application-layer encryption

Set in `.env` (never commit the key):

```env
RFP_DB_ENCRYPTION_KEY=<base64-encoded-32-byte-key>
```

Generate a key (PowerShell):

```powershell
[Convert]::ToBase64String((1..32 | ForEach-Object { Get-Random -Maximum 256 }))
```

After enabling, **re-ingest** the knowledge base so stored chunks are encrypted. Existing plaintext indexes continue to work until re-ingested.

## REST API (bench / product)

When the API is reachable on a network, set an API key so only authorized clients can call `/api/*`:

```env
RFP_API_KEY=<long-random-secret>
```

Clients send header `X-API-Key: <same value>`. `/api/health` and `/api/status` stay unauthenticated for probes. Leave `RFP_API_KEY` unset for passwordless local dev.

## MCP production profile

```env
CLOUD_INFERENCE_ENABLED=false
MCP_REQUIRE_LOCAL_INFERENCE=true
RETRIEVAL_AUDIT_ENABLED=true
```

- `MCP_REQUIRE_LOCAL_INFERENCE=true` (default): MCP refuses to start if cloud embed/rerank would send passage text to third parties.
- `RETRIEVAL_AUDIT_ENABLED=true`: append-only `logs/retrieval_audit.jsonl` (query hash, sources, scores — no full passages).

## Ingest integrity

```env
INGEST_QUARANTINE_SUSPICIOUS=false
```

When `true`, files with hidden-text or instruction-like patterns are skipped instead of indexed.

Primary ingest: `python ingestor/build_db.py` with `INGEST_FILES` set.

## Data sent to Claude

Retrieved RFP passages are returned to **Anthropic Claude** as MCP tool results. That is expected RAG behavior for Claude Desktop. Keep `CLOUD_INFERENCE_ENABLED=false` so embed/rerank does not additionally send text to TIR/Gemini/Jina during retrieval.
