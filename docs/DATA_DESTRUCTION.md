# Data destruction runbook

Operator procedures for removing RFP or client data from the local knowledge base.

## Scope

Production path: **CLI ingest** and optional **API bench** (`POST /api/ingest/delete`, `POST /api/ingest/clean`). MCP has **no** delete tools.

## Delete one document (by source filename)

1. Stop MCP server if running (releases Chroma file handles).
2. Call delete by indexed `source` metadata (filename only, e.g. `proposal_2024.pdf`):
   - API: `POST /api/ingest/delete` with body `{"filename": "proposal_2024.pdf"}`
   - Or re-ingest via `ingestor/ingest_one_file.py` after removing file from staging (replaces chunks for that source).
3. Verify: `get_knowledge_base_status` / MCP status — document absent from source list.
4. Remove file from `vector_db/uploads/` or `knowledge_base/` if copies remain.

## Delete entire knowledge base

1. Stop MCP and API.
2. `INGEST_CLEAN_FIRST=true` rebuild, or API `POST /api/ingest/clean` (wipes collection, BM25, staging).
3. Optionally delete `vector_db/` directory and re-ingest from scratch.

## Accepted organizational standard (no forced VACUUM)

- **Logical deletion** via Chroma `delete` / collection wipe is the supported application mechanism.
- **Full-volume encryption (BitLocker)** on the host drive protects data at rest after deletion.
- **Backups:** Encrypted backup policy must align with retention; restoring an old backup can resurrect deleted data.

### Residual risk

SQLite (Chroma) may retain recoverable free pages until compacted. This is **not** treated as cryptographic erasure.

### Optional advanced step (ops only)

After all services stopped and collection deleted:

```text
sqlite3 vector_db/chroma.sqlite3 "VACUUM;"
```

This may reclaim file space only; it does not replace backup discipline or volume encryption.

## Encrypted chunks

If `RFP_DB_ENCRYPTION_KEY` was used, deleting logical rows removes ciphertext from the active index. Rotate or destroy the key only under key-management policy (makes existing ciphertext unreadable).
