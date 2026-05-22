# SmartD UI — implementation tracker

**Purpose:** Execution source of truth for [UI_BUILD_PLAN.md](./UI_BUILD_PLAN.md).  
**Scope (current program):** **Product UI only** — `ui/index.html` → `ui/src/main.jsx` → `ProductApp` (port **3000**).  
**Deferred:** Bench UI (`ui/bench.html`, port **3001**) unless the user expands scope.  
**Not in this program:** `api/**`, `src/local_rag/**` (kernel) — call existing REST routes only; no retrieval logic in React.

**Last program update:** 2026-05-21 (UI0 + UI1 + U2-02 product slice)

---

## How to use this file

1. Pick **1–3 IDs** from the active **UI slice** (UI0 → UI3); do not mix unrelated layers in one PR.
2. Read the **Plan §** for each ID in [UI_BUILD_PLAN.md](./UI_BUILD_PLAN.md) before coding.
3. Set status to `in-progress`, then **re-verify in code** (`ui/src/`, file:line + Network tab for API calls). Update **Evidence**.
4. Mark `done` only when the plan’s **Done when** criteria pass (manual smoke on port 3000).
5. If the plan claim is wrong, mark `obsolete` and note why in **Notes**.
6. **Max 700 lines** per touched source file (workspace rule).

### Status values

| Status | Meaning |
|--------|---------|
| `unverified` | Not re-checked since tracker creation |
| `verified-open` | Confirmed in code; fix not shipped |
| `in-progress` | Active branch / session |
| `done` | Shipped + acceptance met |
| `deferred-bench` | Bench-only; out of product program |
| `obsolete` | Plan wrong or superseded |
| `wontfix` | Explicitly declined |

---

## Active program: Product UI (port 3000)

### UI slice order

| Slice | IDs | Goal |
|-------|-----|------|
| **UI0** | U0-01 … U0-05 | Foundation — shadcn, router, TanStack Query, Sonner, ErrorBoundary |
| **UI1** | U1-01 … U1-06 | Critical wiring — stream, ingest progress, copy, history, scoped search, API guards |
| **UI2** | U2-01 … U2-05 | MVP surfaces — structure CRUD, Query page, templates, models, settings shell |
| **UI3** | U3-01 … U3-10 | Polish — citations, health banner, audit log, canvas, onboarding (product) |

**Order:** UI0 → UI1 → UI2 → UI3. **Do not start UI2 before UI1 product rows are done or explicitly deferred.**

**Bench:** Rows marked `deferred-bench` may be done opportunistically but do not block product MVP.

### Plan § map (required on every `done` row)

| IDs | Section in [UI_BUILD_PLAN.md](./UI_BUILD_PLAN.md) |
|-----|---------------------------------------------------|
| U0-01 … U0-05 | §7 Layer 0 — `### Step 0.n` |
| U1-01 … U1-06 | §8 Layer 1 — `### L1.n` |
| U2-01 … U2-05 | §9 Layer 2 — `### L2.n` |
| U3-01 … U3-10 | §10 Layer 3 — table `L3.n` |
| Q1 … Q11 | §12 Known API Quirks |

### Overlap with framework tracker (informational)

| UI ID | Framework §6 ID | Note |
|-------|-----------------|------|
| U1-02 | U10 | Ingest progress — product `StudioFilesStep` |
| U1-03 | U4 | Copy — `OperateGeneratePreview` |
| U1-04 | U5 | Query history — `StudioTryConnect` |
| U1-01 | U1 | Streaming — product path still open (`OperateGeneratePreview`) |
| U3-02, U3-03 | U11 | Log search/download — shared `LogPanel` (product + bench) |
| U2-01 | done | Structure CRUD in Platform Builder + RagStudio via shared panel |

---

## Layer 0 — Foundation (UI0)

| ID | Slice | Status | Plan § | Summary | Primary files | Test / evidence | Notes |
|----|-------|--------|--------|---------|---------------|-----------------|-------|
| U0-01 | UI0 | done | §7 Step 0.1 | shadcn/ui + design tokens | `index.css`, `components/ui/button.jsx`, `lib/utils.js` | `npm run build` | CSS vars + Button; full shadcn set incremental |
| U0-02 | UI0 | done | §7 Step 0.2 | React Router v6 (HashRouter) | `main.jsx`, `ProductApp.jsx`, `ProductLayout.jsx` | `/#/builder`, `/#/query`, back button | |
| U0-03 | UI0 | done | §7 Step 0.3 | TanStack Query provider + base hooks | `app/AppProviders.jsx`, `hooks/useApiQuery.js` | Devtools; structure/health queries | |
| U0-04 | UI0 | done | §7 Step 0.4 | Unify toast → Sonner | `AppProviders.jsx`, `Settings.jsx` | Product settings uses `toast.*` | Bench KB toast deferred-bench |
| U0-05 | UI0 | done | §7 Step 0.5 | ErrorBoundary per route | `ProductApp.jsx` | Each route wrapped | |

---

## Layer 1 — Critical wiring (UI1)

| ID | Slice | Status | Plan § | Summary | Primary files | Test / evidence | Notes |
|----|-------|--------|--------|---------|---------------|-----------------|-------|
| U1-01 | UI1 | done | §8 L1.1 | Streaming generate (product) | `OperateGeneratePreview.jsx`, `QueryPage.jsx` | Token stream on Operate + Ask | |
| U1-02 | UI1 | done | §8 L1.2 | IngestProgressBar wired | `StudioFilesStep.jsx` | Index job shows phase + N/M | |
| U1-03 | UI1 | done | §8 L1.3 | CopyButton on answers | `OperateGeneratePreview.jsx`, `QueryPage.jsx` | | |
| U1-04 | UI1 | done | §8 L1.4 | QueryHistoryList wired | `StudioTryConnect.jsx`, `QueryPage.jsx` | | |
| U1-05 | UI1 | done | §8 L1.5 | `scopeNodeId` → scoped search | `LibraryOperate.jsx:scopeNodeId` | `parent_id` from workspace tree | |
| U1-06 | UI1 | done | §8 L1.6 | API shape guards | `api-errors.js`, `api.js`, `builder-api.js`, `normalize-result.js` | parseApiDetail + normalizeResult | Q2 bench deferred-bench |

---

## Layer 2 — MVP surfaces (UI2)

| ID | Slice | Status | Plan § | Summary | Primary files | Test / evidence | Notes |
|----|-------|--------|--------|---------|---------------|-----------------|-------|
| U2-01 | UI2 | done | §9 L2.1 | Collection CRUD in Platform Builder | `StructureEditorPanel.jsx`, `BlockInspector.jsx`, `DeleteNodeDialog.jsx`, `useStructureMutations.js` | `npm run build`; Platform Builder → Organization block | Plan §9 L2.1; TanStack invalidate `['workspace','structure']` |
| U2-02 | UI2 | done | §9 L2.2 | End-user Query page (Screen P5) | `QueryPage.jsx`, `/query` nav | Stream + search + filters + history | |
| U2-03 | UI2 | done | §9 L2.3 | Prompt template library UI | `TemplatesPage.jsx`, `TemplatePickerPanel.jsx`, `templates-api.js` | `npm run build`; `/settings/templates`; GeneratorPanel picker | Plan §9 L2.3 |
| U2-04 | UI2 | done | §9 L2.4 | Model download UI | `ModelsPanel.jsx`, `models-api.js`, `useLocalModels.js` | `npm run build`; `/settings/models` download/uninstall | Plan §9 L2.4 |
| U2-05 | UI2 | done | §9 L2.5 | Product Settings fully wired | `ProductSettings.jsx`, nested routes | Server config + models + templates nav | |

---

## Layer 3 — Polish (UI3)

| ID | Slice | Status | Plan § | Summary | Primary files | Test / evidence | Notes |
|----|-------|--------|--------|---------|---------------|-----------------|-------|
| U3-01 | UI3 | deferred-bench | §10 L3.1 | Benchmark run persistence | `Benchmark.jsx` | — | Bench only |
| U3-02 | UI3 | done | §10 L3.2 | Log panel text search | `LogPanel.jsx` | Filter messages | Shared product + bench |
| U3-03 | UI3 | done | §10 L3.3 | Log panel download | `LogPanel.jsx` | ↓ save exports txt | |
| U3-04 | UI3 | deferred-bench | §10 L3.4 | Benchmark pass/fail per row | `Benchmark.jsx` | — | Bench only |
| U3-05 | UI3 | done | §10 L3.5 | Canvas position persistence | `canvas-persistence.js`, `PlatformBuilder.jsx`, `LibraryBuilder.jsx` | Server canvas + localStorage by `design_version` | Plan §10 L3.5 |
| U3-06 | UI3 | done | §10 L3.6 | Answer citations display | `AnswerSources.jsx`, `QueryPage.jsx`, `OperateGeneratePreview.jsx`, `Search.jsx` | Badge list + fallback from `results` | Plan §10 L3.6 |
| U3-07 | UI3 | done | §10 L3.7 | Onboarding / guided flow | `OnboardingWizardPage.jsx`, `ProductOnboarding.jsx`, `RagStudio.jsx` | `/onboarding`; banner + step links | Plan §10 L3.7 |
| U3-08 | UI3 | done | §10 L3.8 | Retrieval audit log viewer | `AuditLogPanel.jsx`, `logs-api.js`, `/settings/audit` | `GET /api/logs/audit`; refresh + limit | Plan §10 L3.8 |
| U3-09 | UI3 | done | §10 L3.9 | Health-aware banner | `ProductLayout.jsx` | Banner when `db_ready=false` | |
| U3-10 | UI3 | done | §10 L3.10 | Duplicate project + tree node | `DuplicateLibraryDialog.jsx`, `LibrariesHub.jsx`, `StructureEditorPanel.jsx` | `POST /api/projects/:id/duplicate`; structure invalidate | Plan §10 L3.10; kernel registers tree node |

---

## API quirks (product handlers)

| ID | Status | Plan § | Summary | Primary files | Notes |
|----|--------|--------|---------|---------------|-------|
| Q1 | done | §12 Q1 | Apply 400 `detail` is JSON string | `api.js`, `builder-api.js` | `parseApiDetail` |
| Q2 | deferred-bench | §12 Q2 | Bench generate optional fields | `bench-api.js` | |
| Q3 | done | §12 Q3 | `test-search` slim results | `normalize-result.js`, `StudioTryConnect.jsx` | |
| Q4 | unverified | §12 Q4 | Config `changed_keys` vs `updated` | `Settings.jsx` | |
| Q5 | unverified | §12 Q5 | Provider models `reachable` | Builder credential test | |
| Q6 | unverified | §12 Q6 | Gemini models `reachable` | Settings cloud panel | |
| Q7 | unverified | §12 Q7 | Generate response guards | `OperateGeneratePreview`, stream handler | |
| Q8 | unverified | §12 Q8 | RFP upload param ignored | — | Do not expose in UI |
| Q9 | done | §12 Q9 | Delete node query params | `DeleteNodeDialog.jsx`, `workspace-api.js` | cascade + hard_project wired |
| Q10 | unverified | §12 Q10 | Create project `template` dropped | — | Hide in forms |
| Q11 | unverified | §12 Q11 | Ingest files shape defensive | `StudioFilesStep.jsx` | |

---

## MVP checklist mirror (§16)

Track high-level MVP rows here; detail lives in UI1–UI3 above.

| MVP row (§16) | Tracker IDs | Status |
|---------------|-------------|--------|
| Collection CRUD | U2-01 | done |
| Product query interface | U2-02 | done |
| Prompt templates UI | U2-03 | done |
| Model download UI | U2-04 | done |
| Scoped search wired | U1-05 | done |
| Streaming answer (product) | U1-01 | done |
| Ingest progress | U1-02 | done |
| URL routing | U0-02 | done |

---

## Changelog (tracker only)

| Date | Change |
|------|--------|
| 2026-05-21 | Tracker created from UI_BUILD_PLAN.md; product-first scope; bench deferred |
| 2026-05-21 | Marked **done**: U1-02, U1-03, U1-04, U3-02, U3-03 (prior wiring session) |
| 2026-05-21 | **UI0 + UI1 done** (product); **U2-02** Query page; U3-09 health banner; Q1, Q3 |
| 2026-05-21 | **U2-01** structure CRUD in Platform Builder (`StructureEditorPanel`, 3-mode delete, collection `project_id` validation); **Q9** |
| 2026-05-21 | **U2-03** prompt template library (`TemplatesPage`, `TemplatePickerPanel`, settings nav); GeneratorPanel template picker |
| 2026-05-21 | **U2-04** local models panel; **U2-05** settings shell (config / models / templates routes) — **UI2 complete** |
| 2026-05-21 | **U3-05** canvas positions: server design + localStorage (`library-canvas.js`, `useCanvasPositions`) |
| 2026-05-21 | **U3-06** `AnswerSources` citations component wired to Query, Operate, Search |
| 2026-05-21 | **U3-07** guided onboarding: `/onboarding` mounts `RagStudio`; banner links to wizard + product screens |
| 2026-05-21 | **U3-08** retrieval audit log at `/settings/audit` |
| 2026-05-21 | **U3-10** duplicate library dialog (Libraries + Organization block); **UI3 product rows complete** |

---

## Session handoff template

```text
Slice: UI1 — U1-01, U1-05, U1-06
Program: Product UI only (port 3000) — see UI_AGENTS.md
Read docs/UI_BUILD_PLAN.md § for each ID before coding.
Out of scope: ui/bench.html, api/, src/local_rag/
Done when: npm run dev (product) + manual acceptance per tracker Evidence
```
