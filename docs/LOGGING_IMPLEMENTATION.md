# Logging system — implementation tracker

**Purpose:** Execution source of truth for [LOGGING_PLAN.md](./LOGGING_PLAN.md).  
**Scope:** Request tracing, HTTP middleware, exception logging, SSE enrichment, log management API, and log UI.  
**Reference:** [LOGGING_PLAN.md](./LOGGING_PLAN.md) (analysis + fix steps; re-verify every slice).

**Last program update:** 2026-05-22 (L1–L6 done; §12 smoke automated)

---

## How to use this file

1. Pick **1–4 IDs** from the active **logging slice** (L1–L6).
2. Read the **Plan §** for each ID in [LOGGING_PLAN.md](./LOGGING_PLAN.md) before coding.
3. Set status to `in-progress`, then **re-verify in code** (file:line). Update **Evidence**.
4. Mark `done` only when tests pass and acceptance criteria in the plan are met.
5. If the plan claim is wrong, mark `obsolete` and note why in **Notes**.

### Status values

| Status | Meaning |
|--------|---------|
| `unverified` | Not re-checked since tracker creation |
| `verified-open` | Confirmed in code; fix not shipped |
| `in-progress` | Active branch / session |
| `done` | Shipped + tested |
| `obsolete` | Plan wrong or superseded |
| `wontfix` | Explicitly declined |

---

## Active program: logging (L1–L6)

### Logging slice order

| Slice | IDs | Goal |
|-------|-----|------|
| **L1** | L1-01 … L1-04 | Request ID contextvar + HTTP logging middleware |
| **L2** | L2-01 | Global exception handler with traceback |
| **L3** | L3-01 … L3-06 | Consistent route logging (no raw queries) |
| **L4** | L4-01 | SSE log entry enrichment |
| **L5** | L5-01 … L5-03 | Log status, rotate, tail API |
| **L6** | L6-01 … L6-03 | LogPanel + LogStatus UI |

**Order:** L1 → L2 → L4 → L3 → L5 → L6.

### Plan § map (required on every `done` row)

| IDs | Section in [LOGGING_PLAN.md](./LOGGING_PLAN.md) |
|-----|--------------------------------------------------|
| L1-01 … L1-04 | §5 Phase 1 |
| L2-01 | §6 Phase 2 |
| L3-01 … L3-06 | §7 Phase 3 |
| L4-01 | §8 Phase 4 |
| L5-01 … L5-03 | §9 Phase 5 |
| L6-01 … L6-03 | §10 Phase 6 |

---

## Phase 1 — Request ID & middleware (L1)

| ID | Slice | Status | Plan § | Summary | Primary files | Test target | Notes |
|----|-------|--------|--------|---------|---------------|-------------|-------|
| L1-01 | L1 | done | §5.1 | `log_request_id` contextvar | `logger.py:38` | `test_logging_l1.py` | |
| L1-02 | L1 | done | §5.1 | Filter + `get_log_context()` + file fmt | `logger.py:90-147` | `test_logging_l1.py` | `request_id_fmt` on file lines |
| L1-03 | L1 | done | §5.2 | `RequestLoggingMiddleware` | `api/middleware/request_log.py` | `test_logging_l1.py` | Skips `/api/health`, `/api/logs/stream` |
| L1-04 | L1 | done | §5.3 | Register middleware in factory | `factory.py:107-114` | `test_logging_l1.py` | Registered **before** CORSMiddleware (inside CORS) |

---

## Phase 2 — Exception handler (L2)

| ID | Slice | Status | Plan § | Summary | Primary files | Test target | Notes |
|----|-------|--------|--------|---------|---------------|-------------|-------|
| L2-01 | L2 | done | §6 | Global `Exception` handler | `factory.py:116-127` | `test_logging_l1.py` | JSON 500 + traceback in log |

---

## Phase 3 — Route logging (L3)

| ID | Slice | Status | Plan § | Summary | Primary files | Test target | Notes |
|----|-------|--------|--------|---------|---------------|-------------|-------|
| L3-01 | L3 | done | §7.2 | `search.py` structured logs | `api/routes/search.py` | manual | No raw query; `log_context(phase=search)` |
| L3-02 | L3 | done | §7.2 | `generate.py` structured logs | `api/routes/generate.py` | manual | `log.exception` on pipeline failure |
| L3-03 | L3 | done | §7.2 | `rfp.py` `log_context(phase=rfp)` | `api/routes/rfp.py` | manual | |
| L3-04 | L3 | done | §7.2 | `ingest.py` phase context | `api/routes/ingest.py` | manual | Upload + job start |
| L3-05 | L3 | obsolete | §7.2 | `config.py` | `api/routes/config.py` | — | Already had `log` — no change |
| L3-06 | L3 | obsolete | §7.2 | `projects.py` | `api/routes/projects.py` | — | Already had `log` — no change |

---

## Phase 4 — SSE enrichment (L4)

| ID | Slice | Status | Plan § | Summary | Primary files | Test target | Notes |
|----|-------|--------|--------|---------|---------------|-------------|-------|
| L4-01 | L4 | done | §8 | `request_id` + `lineno` in SSE entries | `logger.py:108-124` | `test_logging_l1.py` | |

---

## Phase 5 — Log management API (L5)

| ID | Slice | Status | Plan § | Summary | Primary files | Test target | Notes |
|----|-------|--------|--------|---------|---------------|-------------|-------|
| L5-01 | L5 | done | §9.1 | `GET /api/logs/status` | `api/routes/logs.py` | `test_logging_l5.py` | |
| L5-02 | L5 | done | §9.2 | `POST /api/logs/rotate` | `logger.py`, `logs.py` | `test_logging_l5.py`, `test_logging_smoke.py` | `rotate_app_log_file()` closes shared handlers (Windows) |
| L5-03 | L5 | done | §9.3 | `GET /api/logs/tail` | `api/routes/logs.py` | `test_logging_l5.py` | |

---

## Phase 6 — UI (L6)

| ID | Slice | Status | Plan § | Summary | Primary files | Test target | Notes |
|----|-------|--------|--------|---------|---------------|-------------|-------|
| L6-01 | L6 | done | §10.1 | Request ID badge in LogLine | `LogPanel.jsx` | `npm run build` | |
| L6-02 | L6 | done | §10.2 | LogStatus widget | `LogStatus.jsx`, `AuditLogPanel.jsx` | `npm run build` | Settings → Audit log |
| L6-03 | L6 | done | §10.3 | Request ID filter input | `LogPanel.jsx` | manual | Exact match on `request_id` |

---

## Changelog

| Date | Change |
|------|--------|
| 2026-05-22 | Tracker created from LOGGING_PLAN.md |
| 2026-05-22 | **L1–L6 done** — middleware, exception handler, route logs, SSE fields, log API, LogPanel/LogStatus; `pytest tests/test_logging_l1.py tests/test_logging_l5.py` |
| 2026-05-22 | **§12 smoke** — `pytest tests/test_logging_smoke.py` (TestClient full app) |

---

## Session handoff template

```text
Slice: L1 — L1-01 … L1-04
Program: Logging — see LOGGING_AGENTS.md
Done when: pytest tests/test_logging_l1.py -q
```
