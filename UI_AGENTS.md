# Agent instructions — SmartD Product UI

This file governs work tracked in **`docs/UI_IMPLEMENTATION.md`** (RAG Studio / SmartD **product** UI on port **3000**). Read it at the start of every UI session.

For **framework kernel** work, use [AGENTS.md](./AGENTS.md) and [docs/FRAMEWORK_IMPLEMENTATION.md](./docs/FRAMEWORK_IMPLEMENTATION.md).  
For **full-stack bugs** (api + kernel security), use [IMPROVEMENT_AGENTS.md](./IMPROVEMENT_AGENTS.md).

---

## Program scope

| In scope | Out of scope (unless user expands) |
|----------|-------------------------------------|
| `ui/src/**` consumed by **product** build (`ui/index.html` → `main.jsx` → `ProductApp`) | `ui/bench.html`, `bench-main.jsx`, `BenchApp.jsx` — **deferred** |
| `ui/package.json` deps needed for product UI (router, shadcn, query) | `api/**`, `src/local_rag/**` — no kernel/API feature work |
| Product manual smoke on `http://localhost:3000` | Rewriting [UI_BUILD_PLAN.md](./docs/UI_BUILD_PLAN.md) prose in the same PR as fixes |

**Source of truth:** [docs/UI_IMPLEMENTATION.md](./docs/UI_IMPLEMENTATION.md)  
**Analysis (required per ID):** [docs/UI_BUILD_PLAN.md](./docs/UI_BUILD_PLAN.md) — read the matching **Plan §** (Layer 0–3 or §12 Q*) before verify/fix; cite **Plan §** when marking `done`.

---

## Mandatory session protocol

### 1. Start

- Read the user’s **UI slice** (e.g. `UI1: U1-01, U1-05`) or continue **next open ID** in slice order (**UI0 → UI3**).
- Open matching rows in `UI_IMPLEMENTATION.md` and the **Plan §** column.
- Open that section in `UI_BUILD_PLAN.md` (e.g. `### L1.5 — Wire scopeNodeId`).
- Reject **deferred-bench** rows unless the user explicitly expands to Bench.

### 2. Verify before coding

For each ID:

1. Read **Plan §** for intent, files, API calls, and **Done when** (treat as hypothesis).
2. Grep + read **call chain** in `ui/src/`; confirm API paths in §11 of the build plan.
3. Set `verified-open` and fill **Evidence** (file:line or manual step). Note drift in **Notes**.
4. If the finding is false, set `obsolete` and stop that ID.

### 3. Implement

- **Minimal diff** — wiring over rewrite; reuse `studio/api.js`, `builder-api.js`, `workspace-api.js`.
- **Framework-first** (`.cursor/rules/rag-studio-framework.mdc`):
  - No hybrid search, RRF, BM25, or Chroma logic in React.
  - No embedding/rerank dropdowns in consumer flows — **search stacks** only.
  - No dimensions, fingerprint, or `local_rag` in operator-facing copy.
  - Manifest truth: `kb.project.yaml` via apply/validate APIs only.
- **Max 700 lines** per touched source file.
- One slice = one PR-sized change (typically 1–3 IDs).

### 4. Test

- Product build: `cd ui && npm run build` (or `npm run dev` for interactive work).
- Manual smoke on port **3000** per **Done when** in the build plan.
- Do **not** require Bench port 3001 for product row completion.
- Optional: add Vitest/Playwright only when the user asks — not required per ID today.

### 5. Finish

- Update tracker: `done` + **Plan §** + Evidence.
- Changelog line in `UI_IMPLEMENTATION.md`.
- Update §16 MVP mirror rows when a feature crosses the line.
- Do **not** commit unless the user asks.

---

## UI slice catalog

| Slice | IDs | Focus |
|-------|-----|--------|
| **UI0** | U0-01 … U0-05 | shadcn, HashRouter, TanStack Query, Sonner, ErrorBoundary |
| **UI1** | U1-01 … U1-06 | Stream, ingest bar, copy, history, scoped search, API guards |
| **UI2** | U2-01 … U2-05 | Structure CRUD, Query page, templates, models, settings shell |
| **UI3** | U3-01 … U3-10 | Polish (product rows only; bench rows deferred) |

**Order:** UI0 → UI1 → UI2 → UI3. Complete **UI0** before routing-dependent UI2 pages.

---

## Definition of done (per ID)

- [ ] Matching section read in `UI_BUILD_PLAN.md` (Plan § cited in tracker)
- [ ] Re-verified in product UI code (Evidence filled)
- [ ] **Done when** from build plan satisfied on port 3000
- [ ] Tracker row `done`
- [ ] No touched source file > 700 lines
- [ ] No `api/` or `src/local_rag/` changes unless user expands program

---

## When plan and code disagree

Trust **code**; mark tracker `obsolete`; optional one-line note in build plan — do not rewrite the full build plan in the same change set.

---

## Pipeline / organization settings (product)

- **Organization → Structure:** hierarchy only (divisions, teams, collections).
- **Organization → Organization defaults:** storage, default embed/rerank, credentials. **Save** runs compile + apply for all libraries in the org.
- **Library → Pipeline:** fixed five steps; optional overrides vs org defaults. **Save** = compile + apply + warm registry refresh. **Reset to default** restores library blocks/overrides.
- **Auth:** API keys only today (`SMARTD_API_KEY` / `SMARTD_API_KEYS`). Per-org admin users and RBAC are not implemented (`StructureNode.permissions` is stored but not enforced).

---

## User message template

```text
Slice: UI1 — U1-01, U1-05
Program: Product UI only (port 3000) — see UI_AGENTS.md
Read docs/UI_BUILD_PLAN.md § for each ID
Out of scope: bench UI, api/, src/local_rag/
```
