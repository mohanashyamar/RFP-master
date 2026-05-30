# API Audit — Endpoint Inventory & Gap Analysis

> Verified against codebase as of 2026-05-30 (post-remediation).
> Source of truth: `api/routes/`, `api/main.py`, `src/local_rag/adapters/fastapi/factory.py`, `src/local_rag/`.

---

## Total Count: 131 unique endpoint handlers across 23 route modules

| Module | Endpoints | Prefix |
|---|---|---|
| `projects.py` | 21 | `/api/projects` |
| `builder.py` | 19 | `/api/builder` |
| `workspace.py` | 13 | `/api/workspace` |
| `organizations.py` | 15 | `/api/organizations` |
| `ingest.py` | 9 | `/api/ingest` |
| `project_ingest.py` | 7 | `/api/projects` |
| `org_query.py` | 5 | `/api/organizations` |
| `logs.py` | 5 | `/api/logs` |
| `templates.py` | 4 | `/api/prompt-templates` |
| `models.py` | 4 | `/api/models` |
| `config.py` | 4 | `/api/config` |
| `health.py` | 4 | `/api` |
| `project_query.py` | 3 | `/api/projects` |
| `project_runtime.py` | 3 | `/api/projects` |
| `admin_keys.py` | 3 | `/api/admin/keys` |
| `admin_ops.py` | 2 | `/api/admin` |
| `generate.py` | 2 | `/api` |
| `rfp.py` | 2 | `/api/rfp` |
| `v1.py` | 2 | `/api/v1` *(aliases)* |
| `environment.py` | 1 | `/api/environment` |
| `providers.py` | 1 | `/api/providers` |
| `mcp_config.py` | 1 | `/api/mcp` |
| `search.py` | 1 | `/api` |

Plus `GET /metrics` registered by telemetry setup (not in `api/routes/`).

**Note:** `POST /api/providers/models` (not GET).

---

## Findings (verified)

### Finding 1 — Deprecation headers (fixed)

Previously, `_ApiDeprecationMiddleware` marked 123/125 routes `Deprecated: true` while only `/api/v1/health` and `/api/v1/status` existed. **Removed** — re-add only when a path has a confirmed `/api/v1` replacement.

### Finding 2 — Redis per-request connections (fixed)

Rate limiter and usage metering now share `api.middleware.redis_client.get_redis_client()` singleton.

### Finding 3 — Usage metering (partially wired → expanded)

`emit_usage_event()` is called from search, generate, ingest, org query, **and** project query, workspace search/stream, org query stream. Requires `REDIS_URL`. Not middleware-wide; route handlers emit explicitly.

### Finding 4 — Legacy global routes (nuanced)

| Route | Org isolation | Notes |
|---|---|---|
| `POST /api/search` | Yes — requires `X-Org-Id` + `assert_caller_may_access_org` | Returns 410 without header |
| `POST /api/ingest/*` | Yes — requires `org_id` + `project_id` | Product UI migrated to `/api/projects/{id}/ingest/*` |
| `POST /api/generate*` | Partial — org-scoped keys blocked; admin keys use active-project singleton | `OperateGeneratePreview` migrated to project stream |

### Finding 5 — Kernel capabilities vs API (updated)

**Embedded in existing routes (not missing):**

- Org chunk stats → `chunk_count` on `GET /api/organizations` and dedicated `GET /api/organizations/{org_id}/stats`
- Workspace validate → `issues[]` on `GET /api/workspace/structure`
- Workspace migrate → `POST /api/workspace/structure/sync?migrate_legacy=true`

**Added in remediation:**

- `GET /api/organizations/{org_id}/troubleshoot`
- `GET /api/organizations/{org_id}/kb-revision`
- `POST /api/projects/{id}/ingest/dry-run`
- `POST /api/admin/bm25/rebuild`
- `GET /api/admin/openapi.json` (admin-gated schema when `/docs` disabled)

### Finding 6 — `workspace_explorer_query.py`

Dependency helper only (FastAPI `Query` deps for explorer routes). Not a missing router.

### Finding 7 — OpenAPI in production (mitigated)

`/docs` and `/openapi.json` remain dev-only. Production consumers use `GET /api/admin/openapi.json` with admin API key.

---

## Dead code removed

| Item | Action |
|---|---|
| `api/ingest_lock.py` | Deleted |
| `api/routes/bench.py`, `bench_upload.py` | Deleted |
| `src/local_rag/bench/*` | Deleted |
| Bench UI (`ui/bench.html`, `BenchApp.jsx`, etc.) | Deleted |
| `tests/test_bench_*.py` | Deleted |
| Orphaned `Search.jsx`, `KnowledgeBase.jsx` | Deleted |
| `create_bench_app` | Renamed to `create_api_app` (deprecated alias kept) |
| `activate_bench` | Renamed to `sync_process_runtime` |

---

## UI / API alignment

| Component | Route |
|---|---|
| `QueryPage.jsx` | `/api/projects/{id}/generate/stream` |
| `OperateGeneratePreview.jsx` | `/api/projects/{id}/generate/stream` |
| `StudioFilesStep.jsx` | `/api/projects/{id}/ingest/*` only |
| `studio/api.js` | Project-scoped ingest helpers only |

Legacy global `/api/ingest/*` and `/api/generate/*` remain for integrators; product UI no longer depends on them.

---

## Summary

| # | Finding | Status |
|---|---|---|
| 1 | Premature deprecation headers | Fixed |
| 2 | Redis client per request | Fixed |
| 3 | Usage metering silent | Expanded (route-level) |
| 4 | Global routes org isolation | Documented; generate gap for admin keys |
| 5 | Missing org/admin endpoints | Added |
| 6 | `workspace_explorer_query` helper | Not a bug |
| 7 | OpenAPI unreachable in prod | Admin-gated endpoint added |
| — | Bench artifacts | Removed |
| — | `app.py` / bench UI residues | Cleaned |
