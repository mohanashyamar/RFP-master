# Migration: RFP env names → SmartD

SmartD (RAG Studio) renamed legacy `RFP_*` environment variables to `SMARTD_*`. There is **no** long-term alias: update `.env`, Docker, and deployment secrets in one pass.

## Environment variable map

| Legacy (removed) | New (required) | Purpose |
|------------------|----------------|---------|
| `RFP_API_KEY` | `SMARTD_API_KEY` | Single admin API key (all orgs) |
| `RFP_API_KEYS` | `SMARTD_API_KEYS` | JSON map `secret → [org_id, …]` or `["*"]` |
| `RFP_ALLOW_INSECURE_API` | `SMARTD_ALLOW_INSECURE_API` | Dev-only: skip API key in production mode |
| `RFP_DB_ENCRYPTION_KEY` | `SMARTD_DB_ENCRYPTION_KEY` | AES-256-GCM for stored text + BM25 HMAC derivation |
| `RFP_BM25_HMAC_KEY` | `SMARTD_BM25_HMAC_KEY` | Optional dedicated BM25 signing key |
| `RFP_API_PORT` | `SMARTD_API_PORT` | Local dev API port (`app.py dev`) |
| `RFP_BENCH_INGEST` | `SMARTD_BENCH_INGEST` | Bench ingest toggle |
| `RFP_STRICT_CONFIG` | `SMARTD_STRICT_CONFIG` | Disallow direct `config.*` mutation |
| `SMARTD_CREDENTIAL_KEY` | *(removed)* | Use `SMARTD_DB_ENCRYPTION_KEY` only |

`COLLECTION_NAME` is unchanged as a variable name. The **default** for the legacy single-index path is now `smartd_kb` (was `rfp_knowledge` / `kb_default`).

**Multi-org collections** are unchanged: `{org_id}_kb` under `projects/_workspace/orgs/{org_id}/vector_db`.

## Example `.env` (local dev)

```env
COLLECTION_NAME=smartd_kb
SMARTD_DB_ENCRYPTION_KEY=
LOCAL_RAG_DEV_MODE=1
# SMARTD_API_KEY=your-secret
```

Generate a 32-byte key (PowerShell):

```powershell
[Convert]::ToBase64String((1..32 | ForEach-Object { Get-Random -Maximum 256 }))
```

## Chroma collection rename (legacy single-KB only)

If you ingested into a collection named `rfp_knowledge` at the root `vector_db/` path:

### Option A — Re-ingest (simplest)

1. Set `COLLECTION_NAME=smartd_kb` in `.env`.
2. Run ingest again into the new collection name.
3. Optionally delete the old `rfp_knowledge` collection via Chroma admin or remove `vector_db/` if disposable.

### Option B — Copy collection in place

Use the Chroma Python client against your existing persist directory:

```python
import chromadb

client = chromadb.PersistentClient(path="vector_db")  # or your VECTOR_DB_PATH
src = client.get_collection("rfp_knowledge")
dst = client.get_or_create_collection("smartd_kb")
# Paginate get/add if the collection is large
batch = src.get(include=["embeddings", "documents", "metadatas"])
dst.add(
    ids=batch["ids"],
    embeddings=batch["embeddings"],
    documents=batch["documents"],
    metadatas=batch["metadatas"],
)
```

Then set `COLLECTION_NAME=smartd_kb` and restart API/MCP.

Org-scoped data (`projects/_workspace/orgs/*/vector_db`, collection `{org_id}_kb`) does **not** need this step.

## Docker / nginx

- Compose: `SMARTD_API_KEY`, `COLLECTION_NAME` default `smartd_kb` — see [`.env.docker.example`](../.env.docker.example).
- UI nginx template injects `SMARTD_API_KEY` as `X-API-Key` to the API service.

## What was not renamed

- [`apps/rfp/`](../apps/rfp/) — reference vertical (RFP synonyms, prompts, domain templates).
- MCP Claude Desktop config key `smartd-org-kb` in snippets (URL and headers use SmartD env names; pass `org_id` on each tool call).
- Audit log tool name `search_rfp_knowledge` in historical retrieval audit entries.

## Verification

```bash
pytest
```

Confirm API title is **SmartD API** at `/docs` and MCP accepts `X-API-Key` from `SMARTD_API_KEY` or `SMARTD_API_KEYS`.
