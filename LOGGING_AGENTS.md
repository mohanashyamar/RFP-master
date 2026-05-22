# Agent instructions — logging system

This file governs work tracked in **`docs/LOGGING_IMPLEMENTATION.md`**. Read it at the start of every logging session.

For **framework kernel** work unrelated to logging, use [AGENTS.md](./AGENTS.md).  
For **product UI** work unrelated to logging, use [UI_AGENTS.md](./UI_AGENTS.md).

---

## Program scope

| In scope | Out of scope (unless user expands) |
|----------|-------------------------------------|
| `src/local_rag/logger.py`, `logging_config.py` (context, SSE buffer, rotation helpers) | Retrieval/ingest/search **logic** changes |
| `src/local_rag/adapters/fastapi/factory.py` (middleware + exception handler registration) | Framework tracker IDs (`B*`, `I*`, …) |
| `api/middleware/request_log.py`, `api/routes/logs.py`, route-level **logging only** in cited routes | Rewriting [LOGGING_PLAN.md](./docs/LOGGING_PLAN.md) prose in the same PR as fixes |
| `ui/src/components/LogPanel.jsx`, `ui/src/components/LogStatus.jsx` | Bench-only UX unless row is shared |
| `tests/**` per tracker **Test target** | |

**Source of truth:** [docs/LOGGING_IMPLEMENTATION.md](./docs/LOGGING_IMPLEMENTATION.md)  
**Analysis (required per ID):** [docs/LOGGING_PLAN.md](./docs/LOGGING_PLAN.md) — read the matching **Phase §** before verify/fix; cite **Plan §** when marking `done`.

---

## Mandatory session protocol

### 1. Start

- Read the user’s **logging slice** (e.g. `L1: L1-01 … L1-04`) or continue **next open ID** in slice order (**L1 → L6**).
- Open matching rows in `LOGGING_IMPLEMENTATION.md` and the **Plan §** column.
- Open that phase in `LOGGING_PLAN.md` (e.g. `## 5. Phase 1`).
- Reject rows marked `obsolete` unless the user expands scope.

### 2. Verify before coding

For each ID:

1. Read **Plan §** for intent, files, and proposed fix (treat as hypothesis).
2. Grep + read **call chain** in cited files.
3. Set `verified-open` and fill **Evidence** (file:line). Note drift from plan in **Notes**.
4. If the finding is false, set `obsolete` and stop that ID.

### 3. Implement

- **Minimal diff** — follow plan steps; no drive-by refactors.
- **Privacy:** do not log raw user queries in plain text (counts/sizes only).
- **Max 700 lines** per touched source file.
- One slice = one PR-sized change (typically 1–4 IDs).

### 4. Test

- Use the **Test target** column; add tests when missing.
- Examples:
  - `pytest tests/test_logging_l1.py -q`
  - `pytest tests/test_logging_l5.py -q`
- Run targeted pytest per slice.

### 5. Finish

- Update tracker: `done` + **Plan §** + Evidence + test path.
- Changelog line in `LOGGING_IMPLEMENTATION.md`.
- Do **not** commit unless the user asks.

---

## Logging slice catalog

| Slice | IDs | Focus |
|-------|-----|--------|
| **L1** | L1-01 … L1-04 | `log_request_id`, HTTP middleware, factory registration |
| **L2** | L2-01 | Global exception handler |
| **L3** | L3-01 … L3-06 | Route-level `log_context` + safe structured logs |
| **L4** | L4-01 | SSE entry enrichment (`request_id`, `lineno`) |
| **L5** | L5-01 … L5-03 | `/api/logs/status`, `/rotate`, `/tail` |
| **L6** | L6-01 … L6-03 | LogPanel request badge/filter; LogStatus widget |

**Order:** L1 → L2 → L4 → L3 → L5 → L6. Complete **L1** before L2. **L4** can ship with L1 (same file).

---

## Session handoff template

```text
Slice: L1 — L1-01 … L1-04
Program: Logging — see LOGGING_AGENTS.md
Read docs/LOGGING_PLAN.md Phase 1 before coding.
Done when: pytest tests/test_logging_l1.py -q
```
