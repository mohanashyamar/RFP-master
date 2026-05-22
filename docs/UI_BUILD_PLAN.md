# SmartD — UI Build Plan

> **Document purpose:** Authoritative, ground-truth UI build plan for SmartD / RAG Studio.  
> Every decision, every screen, every component, every API call is specified here.  
> A developer picking this up cold should never need to ask "where does this go?" or "what calls what?"  
> **Read before writing any code.**  
> Last updated: 2026-05-21  
> **Execution tracker:** [UI_IMPLEMENTATION.md](./UI_IMPLEMENTATION.md) · **Agent protocol:** [UI_AGENTS.md](../UI_AGENTS.md)  
> Cross-references: [PRODUCT_VISION.md](./PRODUCT_VISION.md) · [FRAMEWORK_DEEP_ANALYSIS.md](./FRAMEWORK_DEEP_ANALYSIS.md) · [FRAMEWORK_IMPLEMENTATION.md](./FRAMEWORK_IMPLEMENTATION.md) §6 (legacy U* IDs)

**This document wins on product UI design.** The tracker wins on **what is done** — re-verify in code before marking `done`.

---

## Table of Contents

1. [What This Document Is](#1-what-this-document-is)
2. [Current State — Honest Inventory](#2-current-state--honest-inventory)
3. [Decision Record — Final Tech Stack](#3-decision-record--final-tech-stack)
4. [The RagStudio.jsx Decision](#4-the-ragstudiojsx-decision)
5. [Information Architecture — Every Screen](#5-information-architecture--every-screen)
6. [Routing Architecture](#6-routing-architecture)
7. [Layer 0 — Foundation](#7-layer-0--foundation)
8. [Layer 1 — Critical Wiring](#8-layer-1--critical-wiring)
9. [Layer 2 — Missing MVP Surfaces](#9-layer-2--missing-mvp-surfaces)
10. [Layer 3 — Polish](#10-layer-3--polish)
11. [API Quick Reference](#11-api-quick-reference)
12. [Known API Quirks — Handle These Everywhere](#12-known-api-quirks--handle-these-everywhere)
13. [Component Inventory](#13-component-inventory)
14. [Design Tokens](#14-design-tokens)
15. [Data Fetching Pattern](#15-data-fetching-pattern)
16. [MVP Scope Checklist](#16-mvp-scope-checklist)

---

## 1. What This Document Is

This is the build plan for the SmartD product UI. It is not aspirational — it is grounded in a full audit of:

- Every existing JSX file in `ui/src/`
- Every API route in `api/routes/`
- Every data schema in `src/local_rag/`
- The product vision in `docs/PRODUCT_VISION.md`
- The gap analysis in `docs/FRAMEWORK_DEEP_ANALYSIS.md §6`

**How to use this document:**

1. Read sections 2–4 before touching any code (orientation).
2. Work through layers 0 → 1 → 2 → 3 in strict order. Do not skip layers.
3. For each item, check the "Done when" criteria before marking it complete in [UI_IMPLEMENTATION.md](./UI_IMPLEMENTATION.md).
4. Cross-check every API call against section 11 (quick reference) and section 12 (known quirks).

**Product-first:** Implement and track **port 3000** (`ProductApp`) first. Bench (port 3001) rows in the tracker are `deferred-bench` unless the user expands scope.

**This document wins when it conflicts with older documents.** If `RAG_STUDIO.md` or `RAG_BUILDER.md` describe something differently, follow this document and update those.

---

## 2. Current State — Honest Inventory

### 2.1 Application Structure

The UI is two separate Vite builds served on two ports:

| App | Entry point | Port | Who uses it |
|-----|------------|------|-------------|
| **Product UI** | `ui/index.html` → `ui/src/main.jsx` → `ProductApp` | 3000 | All users (operators, knowledge managers, end users) |
| **Bench UI** | `ui/bench.html` → `ui/src/bench-main.jsx` → `BenchApp` | 3001 | Developers and IT only |

Both proxy `/api/*` to the FastAPI backend on port 8000 (default). Port is configurable via `RFP_API_PORT` env var.

### 2.2 What Is Built and Working

| Component | File | Status |
|-----------|------|--------|
| Platform Builder canvas | `pages/builder/PlatformBuilder.jsx` | ✅ Works — ReactFlow canvas, block inspector, credentials |
| Library Pipeline canvas | `pages/builder/LibraryBuilder.jsx` | ✅ Works — ReactFlow, 6 blocks, per-block config |
| Library Operate view | `pages/builder/LibraryOperate.jsx` | ✅ Works — file upload, ingest, try-and-connect |
| Generator Panel | `pages/builder/generator/GeneratorPanel.jsx` | ✅ Works — system prompt, user template, preview |
| Libraries Hub | `pages/builder/LibrariesHub.jsx` | ✅ Works — library picker, operate/pipeline toggle |
| SSE log streaming | `components/LogPanel.jsx` | ✅ Works — backfill + live stream, level filter |
| SSE generate streaming | `studio/stream-generate.js` | ✅ Works — ReadableStream reader, token + done events |
| Search + generate page | `pages/Search.jsx` | ✅ Works — but answer is not streamed token-by-token |
| Knowledge Base (bench) | `pages/KnowledgeBase.jsx` | ✅ Works — upload, ingest, file list |
| Settings page | `pages/Settings.jsx` | ✅ Works — all inference/retrieval config |
| Benchmark page | `pages/Benchmark.jsx` | ✅ Works — latency harness, CSV export |
| Dashboard | `pages/Dashboard.jsx` | ✅ Works — health status, doc list |
| Global config context | `context/InferenceStackContext.jsx` | ✅ Works — config fetch, cloud/local detection |
| API modules | `studio/api.js`, `workspace-api.js`, `builder-api.js`, `bench-api.js` | ✅ Work — thin wrappers around `fetch` |
| Query history hook | `hooks/useQueryHistory.js` | ✅ Exists — localStorage-backed, not wired to UI |
| Ingest progress bar | `components/IngestProgressBar.jsx` | ✅ Exists — not wired in LibraryOperate |
| Copy button | `components/CopyButton.jsx` | ✅ Exists — not wired to answer areas |
| Query history list | `components/QueryHistoryList.jsx` | ✅ Exists — not wired to Search or StudioTryConnect |
| Metadata filter select | `pages/studio/MetadataFilterSelect.jsx` | ✅ Exists — calls API, needs verified wiring |
| Structure tree | `pages/studio/StructureTree.jsx` | ✅ Exists — lives in RagStudio wizard, not in ProductApp |
| Structure toolbar | `pages/studio/StructureToolbar.jsx` | ✅ Exists — same |
| Structure node panel | `pages/studio/StructureNodePanel.jsx` | ✅ Exists — same |
| Studio Try & Connect | `pages/studio/StudioTryConnect.jsx` | ✅ Exists — scopeNodeId unwired from LibraryOperate |

### 2.3 Known Structural Problems

| Problem | Impact | Where |
|---------|--------|-------|
| No router — all navigation is `useState` | No back button, no bookmarks, no deep-links | Every component |
| No component library | Toast has 3 implementations, Button duplicated 40+ times | Everywhere |
| No data-fetching abstraction | Loading states reinvented in every component | Every page |
| No React Error Boundaries | One crash kills the entire tab | Every tab |
| `RagStudio.jsx` is unmounted but not removed | 452 lines + 20 `useState` calls of dead weight; contains reusable tree components | `pages/studio/RagStudio.jsx` |
| `scopeNodeId` never passed to `StudioTryConnect` from `LibraryOperate` | Scoped search is permanently disabled in the product UI | `LibraryOperate.jsx` |
| No Tailwind design tokens | Colors are scattered as `indigo-600` / `slate-800` strings — 40+ files to update if palette changes | `tailwind.config.js` |
| `InferenceStackContext` is the only global state | Fine for config; will be a problem as workspace tree state is needed globally | `context/InferenceStackContext.jsx` |

### 2.4 What Is Missing Entirely

These items have no code anywhere in the UI:

| Missing feature | Vision §  | Layer |
|----------------|-----------|-------|
| Collection CRUD (create/rename/move/delete) in Platform Builder | §4.2, §12 | L2 |
| Clean end-user query interface | §4.6, §12 | L2 |
| Prompt template library (browse/create/edit/assign) | §4.5, §12 | L2 |
| Model download UI (browse catalog, download, status) | §5.1 | L2 |
| Product settings tab wired fully | §4.4, §12 | L2 |
| URL routing in either app | — | L0 |
| React Error Boundaries | — | L0 |
| Streaming answer display (tokens rendered as they arrive) | U1 | L1 |
| Answer citations rendered (sources are in API response but not shown) | §8 | L1 |

---

## 3. Decision Record — Final Tech Stack

### Keep (do not migrate away from)

| What | Reason |
|------|--------|
| **Vite 5** | Split-bundle architecture (product / bench) works correctly. No benefit to migrating to Next.js for a local/on-prem deployment with no SSR need. |
| **React 18** | Concurrent features, `useTransition`, `Suspense` boundaries — all useful for streaming and async states. |
| **Tailwind CSS 3** | Already set up. shadcn/ui is built on Tailwind. Keep Tailwind, add CSS variables on top of it. |
| **@xyflow/react** | The canvas drag-and-drop builder is a core differentiator. It works. Do not touch it. |
| **Two-app bundle split** | Port 3000 (product) and port 3001 (bench) are separate entry points. Keep them separate — it enforces the product/bench boundary from the vision. |

### Add (do not substitute alternatives)

| What | Version | Why |
|------|---------|-----|
| **shadcn/ui** | latest (`npx shadcn@latest`) | Not a library — components are copied into the project. Zero runtime dependency. Tailwind-native. Gives Button, Input, Dialog, Sheet, Select, Combobox, Progress, Tabs, Badge, Toast/Sonner, Table, DropdownMenu, Form, Sidebar. Eliminates the 40+ duplicated Button/Input/Toast patterns today. |
| **React Router v6** | `^6.x` (not v7) | v7 (Remix-based) introduces file-based routing and loader/action concepts that would require a large refactor. v6 adds URL routing as a minimal, non-breaking addition to the existing component tree. Install via `npm install react-router-dom@6`. |
| **TanStack Query** | `^5.x` | Replaces 40+ `useEffect(() => fetch().then())` patterns with `useQuery` / `useMutation`. Gives automatic loading states, error states, background refetch, and cache. Does not require rewriting existing components all at once — migrate incrementally per page. |
| **Sonner** | latest | The recommended toast library for shadcn/ui. One `<Toaster />` in the app root, then `toast.success()` / `toast.error()` anywhere. Replaces the 3 existing toast implementations. |

### Do NOT add

| What | Why not |
|------|---------|
| TypeScript migration | Too disruptive to existing 50+ JSX files. Not blocking MVP. Can be done post-MVP as a separate migration. |
| Redux / Zustand | TanStack Query + React Context covers all current state needs. Adding a state manager now would introduce complexity without benefit. |
| Next.js | No SSR benefit. Migrating Vite config to Next.js would take a week with no user-facing improvement. |
| Axios | Not needed. The existing `fetch`-based `request()` wrapper is correct. TanStack Query wraps it cleanly. |

---

## 4. The RagStudio.jsx Decision

### What it is

`ui/src/pages/studio/RagStudio.jsx` is a fully-built 6-step setup wizard (Name → Structure → Database → Files → Quality → Try & connect). It is **not mounted** anywhere in the product build. `main.jsx` renders `ProductApp`, not `RagStudio`.

It contains three highly valuable extracted components that the Platform Builder needs:
- `StructureTree.jsx` — renders the workspace node tree
- `StructureToolbar.jsx` — create/rename/move/delete actions
- `StructureNodePanel.jsx` — right-panel detail editor for a selected node

### Decision: Extract, do not delete

1. **`StructureTree`, `StructureToolbar`, `StructureNodePanel`** — keep these files exactly where they are (`pages/studio/`). They will be imported into the Platform Builder's Organization block inspector.

2. **`RagStudio.jsx` itself** — keep the file but do not mount it yet. It will be evaluated in Layer 3 as a candidate for a guided first-run onboarding flow triggered by the "Getting started" banner (`ProductOnboarding.jsx`). Do not delete it now.

3. **`StudioStructureStep.jsx`** — this is the step wrapper inside RagStudio that uses the tree components. It can serve as a reference for wiring in Platform Builder, but is not reused directly.

### Why not delete

The `StructureTree`/`StructureToolbar`/`StructureNodePanel` components inside `pages/studio/` are the only built implementations of workspace tree management. Deleting them would mean rebuilding from scratch.

---

## 5. Information Architecture — Every Screen

### 5.1 Product UI — Port 3000

These are the screens that exist or must be built in `ProductApp`.

---

#### Screen P1 — Platform Builder

**URL:** `/builder`  
**Tab:** "Platform builder" (first tab in ProductApp)  
**Who uses it:** IT admin, knowledge manager (first-time setup)

**What it contains:**
- `PlatformBuilder.jsx` — ReactFlow canvas with 5 blocks
  - Search database block → ChromaDB provider config
  - Organization block → **opens Structure panel** (see P1a below)
  - Indexing model block → embedding model selection
  - Reranking model block → reranker selection
  - Credentials block → API key management
- `BlockInspector.jsx` — right-side panel, changes based on selected block
- Credentials section below canvas — list + add/test/delete credentials
- Action bar — Save, Save & compile, Compile buttons

**What is currently broken/missing:**
- Organization block inspector does NOT show the tree editor (shows only org name input)
- Canvas node positions reset on every state change (U9, Layer 3)

**API calls:**
- `GET /api/workspace/structure` — load workspace tree
- `PATCH /api/workspace/organization` — update org name/storage profile
- `POST /api/workspace/structure/nodes` — create node
- `PATCH /api/workspace/structure/nodes/:id` — rename/update tags
- `POST /api/workspace/structure/nodes/:id/move` — drag-and-drop move
- `DELETE /api/workspace/structure/nodes/:id` — delete (cascade options)
- `GET /api/builder/platform/design` — load design
- `PUT /api/builder/platform/design` — save design
- `POST /api/builder/platform/design/compile` — compile
- `GET /api/builder/models` — embedding/reranker model list
- `GET /api/builder/credentials` — credential list
- `POST /api/builder/credentials` — add/update credential
- `DELETE /api/builder/credentials/:id` — delete credential
- `POST /api/builder/credentials/:id/test` — test credential

---

#### Screen P1a — Structure Editor (panel inside P1)

**URL:** `/builder` (same URL — it's a panel, not a separate page)  
**Trigger:** Clicking the Organization block on the Platform Builder canvas  
**Who uses it:** IT admin, knowledge manager

**What it contains (rendered inside `BlockInspector` when Organization block is selected):**
- Org name input + storage profile picker
- `StructureToolbar` — Add child / Rename / Move / Delete buttons
- `StructureTree` — visual tree of all nodes (org → divisions → teams → collections)
- `StructureNodePanel` — node detail editor (right of tree or below tree)
- Delete confirmation dialog with cascade options

**Constraints from schema:**
- Fixed-mode hierarchy: `organization → division → team → collection`
- `project_id` regex: `^[a-z0-9][a-z0-9_-]{0,63}$` — validate on create/rename
- The organization root cannot be moved or deleted
- `default_tags` on a node are inherited from ancestors automatically — show inherited tags as read-only in the panel with a "Inherited" badge

**API calls:** (same as P1 workspace routes)

---

#### Screen P2 — Libraries Hub

**URL:** `/libraries`  
**Tab:** "Libraries" (second tab in ProductApp)  
**Who uses it:** All users

**What it contains:**
- Library dropdown (select active library)
- Mode toggle: **Operate** | **Pipeline** (per-library sub-mode)
  - Operate mode → renders `LibraryOperate` (Screen P3)
  - Pipeline mode → renders `LibraryBuilder` (Screen P4)
- `ProductOnboarding` banner (dismissible "Getting started" checklist)

**API calls:**
- `GET /api/projects` — load library list
- `GET /api/workspace/structure` — to populate dropdown with display names

---

#### Screen P3 — Library Operate

**URL:** `/libraries/:id` or `/libraries/:id/operate`  
**Sub-mode of:** P2 (Libraries Hub)  
**Who uses it:** Knowledge manager, team lead

**What it contains:**
- Library name + last-indexed status
- File type checkboxes (Documents / Spreadsheets)
- Corpus tag inputs (Team, Year, Category, Business Unit)
- AI enrichment toggle (disabled if no LLM configured)
- Folder sync panel (collapsible)
- File upload zone (drag-and-drop + file picker)
- Staged file list
- "Index now" button + "Rebuild from scratch" button + "Preview passages" button
- `IngestProgressBar` — **must be wired** (component exists, not connected)
- Ingest log tail
- **Try & connect section** (`StudioTryConnect`)
  - Scope toggle (single library / scoped to parent node)
  - `scopeNodeId` — **must be passed** from workspace structure (currently always `undefined`)
  - `MetadataFilterSelect` for each corpus tag field
  - Query input + "Test search" button (Enter key)
  - `QueryHistoryList` — **must be wired** (component exists)
  - Results list (source, rerank score, 200-char excerpt)
  - `CopyButton` on answer area — **must be wired**
  - "Copy MCP connection" link
  - "Export for IT" link
- Generate preview (`OperateGeneratePreview`) — visible only if `generationEnabled=true` in library manifest

**Critical fix:** `LibraryOperate` never passes `scopeNodeId` to `StudioTryConnect`. Fix: load workspace structure on mount, find the parent node of the current library's `project_id`, pass that node's `id` as `scopeNodeId`.

**API calls:**
- `GET /api/projects/:id` — load manifest (check `generation.enabled`)
- `POST /api/ingest/upload` — file upload
- `GET /api/ingest/files` — staged file list
- `DELETE /api/ingest/files/:filename` — remove staged file
- `POST /api/ingest/start` — start indexing
- `GET /api/ingest/job` — poll job status (use `setInterval` or TanStack Query refetchInterval)
- `POST /api/ingest/clean` — wipe index
- `POST /api/projects/:id/preview` — preview chunks
- `POST /api/projects/:id/connector/folder` — folder sync
- `POST /api/projects/:id/test-search` — test query (single library)
- `POST /api/workspace/search` — scoped query (needs `scopeNodeId`)
- `GET /api/projects/:id/metadata-values?field=team` — populate filter dropdowns
- `POST /api/builder/libraries/:id/generate-preview` — generate answer preview
- `GET /api/projects/:id/mcp-snippet` — MCP connection info

**Note on test-search response shape:** `POST /api/projects/:id/test-search` returns `{document, source, score}` per result — NOT the full `ChunkResult` shape from `/api/search`. The UI must handle both. Do not assume `rerank_score`, `doc_type`, or `chunk_id` fields exist on test-search results.

---

#### Screen P4 — Library Pipeline (Canvas)

**URL:** `/libraries/:id/pipeline`  
**Sub-mode of:** P2 (Libraries Hub)  
**Who uses it:** IT admin, knowledge manager (advanced configuration)

**What it contains:**
- `LibraryBuilder.jsx` — ReactFlow pipeline canvas
  - 6 blocks: Sources → Chunking → Index → Search → Generator → Connect
  - Block inspector panel on the right
  - Generator block → full `GeneratorPanel` (prompts, model, temperature, context profile)
  - Connect block → MCP export info
- Model override dropdowns (embedding + reranker, can inherit platform default)
- Action bar: Save, Save & compile, Apply

**Important for Generator block:**
- Currently shows raw textareas for system prompt and user template
- This is where the prompt template picker will be integrated (Layer 2)
- The `GeneratorPanel` component needs a "Select template" button that opens a sheet/dialog showing the template library

**API calls:**
- `GET /api/builder/libraries/:id/design` — load design
- `PUT /api/builder/libraries/:id/design` — save design
- `POST /api/builder/libraries/:id/apply` — apply manifest
  - ⚠️ On 400 error, `detail` is a JSON-string: `JSON.parse(err.detail)` before showing message
- `GET /api/builder/libraries/:id/prompts` — load prompts
- `PUT /api/builder/libraries/:id/prompts` — save prompts
- `GET /api/builder/models` — model list for override dropdowns
- `GET /api/prompt-templates` — template list for template picker (Layer 2)
- `GET /api/prompt-templates/:id` — template detail

---

#### Screen P5 — End-User Query Interface

**URL:** `/query`  
**Tab:** "Search" (fourth tab in ProductApp — new tab to add)  
**Who uses it:** End users (team members who query the knowledge base)

**This screen does NOT exist yet. It must be built in Layer 2.**

**What it contains:**
- Collection/scope picker at the top (dropdown: individual library or grouping node for scoped search)
- `MetadataFilterSelect` for each corpus tag field (collapsed by default, expandable)
- Query input (large, prominent) + submit button (Enter key works)
- `QueryHistoryList` — recent queries, click to reuse
- Answer area:
  - Streaming tokens displayed as they arrive (wire `stream-generate.js`)
  - "Generating..." skeleton while streaming
  - Final answer with `CopyButton`
  - Cited sources below the answer (file names from `sources` field in response)
- Retrieved chunks (collapsible section below answer):
  - Each chunk shows: source file, score, 200-char excerpt
  - "Show more" toggle per chunk
- Empty/no-match state: "No results found" with suggestion to check filters or rephrase
- Error state: clear message when LLM provider not configured or KB is empty

**This is the product vision §4.6 screen.** It must have ZERO file-management controls. Users never see upload zones, ingest buttons, or index status here.

**API calls:**
- `GET /api/projects` — populate collection picker
- `GET /api/workspace/structure` — populate scope (grouping node) picker
- `POST /api/generate/stream` — streaming answer (SSE, use `stream-generate.js`)
- `POST /api/workspace/search` — scoped retrieval (no generation)
- `GET /api/projects/:id/metadata-values?field=:field` — populate filter dropdowns
- `GET /api/health` — check readiness before first query

---

#### Screen P6 — Platform Settings

**URL:** `/settings`  
**Tab:** "Settings" (third tab in ProductApp)  
**Who uses it:** IT admin

**What it currently has:** `ProductSettings.jsx` wraps `Settings.jsx` with a description paragraph. `Settings.jsx` is fully built for the Bench UI and contains all inference/retrieval config grouped by section.

**What it needs additionally:**
- Model management section (browse catalog, see installed models, download) — Layer 2
- Prompt template library management (browse/create/edit/delete templates) — Layer 2

**API calls:** (all existing, from `Settings.jsx`) plus:
- `GET /api/models/local` — installed model list
- `POST /api/models/download` — download model
- `GET /api/prompt-templates` — template list
- `GET /api/prompt-templates/:id` — template detail
- `POST /api/prompt-templates` — create/save template
- `DELETE /api/prompt-templates/:id` — delete template

---

### 5.2 Bench UI — Port 3001

These screens exist and work. They only need incremental improvements (Layer 3 and below).

| Screen | URL | Current component | Notes |
|--------|-----|-------------------|-------|
| B1 — Settings | `/` | `BenchApp.jsx` → `Settings.jsx` | Full inference + retrieval config |
| B2 — Knowledge Base | `/kb` | `KnowledgeBase.jsx` | Upload, ingest, file list, wipe |
| B3 — Search Playground | `/search` | `Search.jsx` | Search + generate, metadata filters |
| B4 — Benchmark | `/benchmark` | `Benchmark.jsx` | Latency harness, CSV export |
| B5 — Dashboard | `/dashboard` | `Dashboard.jsx` | Health status, doc list |
| B6 — Model Lab | `/model-lab` | `BenchModelLab.jsx` | Probe model dims, validate combos |

Current navigation is `useState` tab switching. React Router will add URLs to these without changing any component logic.

---

## 6. Routing Architecture

### 6.1 Two independent routers (do not merge the apps)

Product (port 3000) and Bench (port 3001) remain separate Vite builds with separate HTML entry points. Each gets its own `<BrowserRouter>` (or `<HashRouter>` — see note below).

**Use `<HashRouter>` for both apps.** Reason: these apps are served as static files by the FastAPI backend (`app.py` serves the built `ui/dist/`). A regular `<BrowserRouter>` with history API requires server-side route fallback configuration. With `<HashRouter>`, all routes use the `#` prefix (e.g., `http://localhost:3000/#/builder`) and no server config is needed.

### 6.2 Product UI route table

```jsx
// ui/src/main.jsx — after React Router is installed
<HashRouter>
  <Routes>
    <Route path="/" element={<Navigate to="/builder" replace />} />
    <Route path="/builder" element={<PlatformBuilderPage />} />
    <Route path="/libraries" element={<LibrariesHubPage />} />
    <Route path="/libraries/:id" element={<Navigate to="operate" replace />} />
    <Route path="/libraries/:id/operate" element={<LibraryOperatePage />} />
    <Route path="/libraries/:id/pipeline" element={<LibraryPipelinePage />} />
    <Route path="/query" element={<QueryPage />} />
    <Route path="/settings" element={<SettingsPage />} />
    <Route path="/settings/models" element={<ModelsPage />} />
    <Route path="/settings/templates" element={<TemplatesPage />} />
  </Routes>
</HashRouter>
```

The top-level tab bar in `ProductApp.jsx` replaces `useState('builder')` with `<Link>` components. The active tab is detected by `useLocation().pathname.startsWith('/builder')` etc.

### 6.3 Bench UI route table

```jsx
// ui/src/bench-main.jsx
<HashRouter>
  <Routes>
    <Route path="/" element={<Navigate to="/settings" replace />} />
    <Route path="/settings" element={<Settings />} />
    <Route path="/kb" element={<KnowledgeBase />} />
    <Route path="/search" element={<Search />} />
    <Route path="/benchmark" element={<Benchmark />} />
    <Route path="/dashboard" element={<Dashboard />} />
    <Route path="/model-lab" element={<BenchModelLab />} />
  </Routes>
</HashRouter>
```

### 6.4 Navigation between apps

The existing "Open product UI ↗" link in `BenchApp.jsx` and "Open bench ↗" link in `ProductApp.jsx` remain as `<a href="http://localhost:3001">` — they are correct and do not change.

The `SETTINGS_NAV_EVENT` custom event (used by Search.jsx to open Settings to a specific sub-section) remains as-is. Do not migrate it to router navigation — it works and the cost of changing it is not justified.

---

## 7. Layer 0 — Foundation

**Rule:** Complete all of Layer 0 before starting Layer 1. Layer 0 steps are atomic — each step has a done condition. Do not mix steps.

---

### Step 0.1 — Install shadcn/ui and define design tokens

**Working directory:** `ui/`

**Commands:**
```bash
npx shadcn@latest init
```

During init, choose:
- Style: **Default**
- Base color: **Slate** (closest to existing `slate-*` usage)
- CSS variables: **Yes**

**After init, update `ui/src/index.css`** to align CSS variables with the existing palette:

```css
:root {
  --background: 0 0% 100%;
  --foreground: 222.2 84% 4.9%;
  --card: 0 0% 100%;
  --card-foreground: 222.2 84% 4.9%;
  --primary: 238 84% 62%;          /* matches existing indigo-600 */
  --primary-foreground: 210 40% 98%;
  --secondary: 215 19% 35%;        /* matches slate-600 */
  --secondary-foreground: 210 40% 98%;
  --muted: 210 40% 96.1%;
  --muted-foreground: 215.4 16.3% 46.9%;
  --accent: 241 100% 97%;          /* matches indigo-50 */
  --accent-foreground: 238 84% 62%;
  --destructive: 0 84.2% 60.2%;   /* red-500 */
  --destructive-foreground: 210 40% 98%;
  --border: 214.3 31.8% 91.4%;     /* slate-200 */
  --input: 214.3 31.8% 91.4%;
  --ring: 238 84% 62%;             /* indigo-600 */
  --radius: 0.5rem;
}
```

**Install these components immediately (in this order):**
```bash
npx shadcn@latest add button
npx shadcn@latest add input
npx shadcn@latest add textarea
npx shadcn@latest add dialog
npx shadcn@latest add sheet
npx shadcn@latest add select
npx shadcn@latest add badge
npx shadcn@latest add progress
npx shadcn@latest add tabs
npx shadcn@latest add dropdown-menu
npx shadcn@latest add form
npx shadcn@latest add label
npx shadcn@latest add separator
npx shadcn@latest add sonner
npx shadcn@latest add table
npx shadcn@latest add tooltip
npx shadcn@latest add combobox
```

Components land in `ui/src/components/ui/`. Do NOT rename or move them.

**Update `tailwind.config.js`** to add CSS variable aliases so existing Tailwind classes still work alongside shadcn variables. The shadcn init does this automatically — verify it added the `content` paths correctly.

**Done when:**
- `ui/src/components/ui/button.jsx` exists
- `import { Button } from '@/components/ui/button'` resolves in a test import
- The app still builds (`npm run dev` shows no errors)
- The CSS variables are visible in browser DevTools on `:root`

---

### Step 0.2 — Install React Router v6

**Working directory:** `ui/`

```bash
npm install react-router-dom@6
```

**Wire into Product UI (`ui/src/main.jsx`):**
```jsx
import { HashRouter } from 'react-router-dom'

root.render(
  <React.StrictMode>
    <HashRouter>
      <InferenceStackProvider>
        <ProductApp />
      </InferenceStackProvider>
    </HashRouter>
  </React.StrictMode>
)
```

**Wire into Bench UI (`ui/src/bench-main.jsx`):**
```jsx
import { HashRouter } from 'react-router-dom'

root.render(
  <React.StrictMode>
    <HashRouter>
      <BenchApp />
    </HashRouter>
  </React.StrictMode>
)
```

**Update `ProductApp.jsx`:** Replace the `activeTab` useState with `<Routes>` as defined in section 6.2. The tab bar replaces `onClick={() => setActiveTab('builder')}` with `<Link to="/builder">`. Active tab detection uses `useMatch('/builder')`.

**Update `BenchApp.jsx`:** Same pattern — replace tab useState with `<Routes>` as defined in section 6.3.

**Do NOT change any page component internals yet.** Only the top-level shell files (`ProductApp.jsx`, `BenchApp.jsx`) change in this step. Every page component still receives the same props it always did.

**Done when:**
- `http://localhost:3000/#/builder` renders Platform Builder
- `http://localhost:3000/#/libraries` renders Libraries Hub
- `http://localhost:3000/#/settings` renders Settings
- Browser back button navigates between tabs correctly
- `http://localhost:3001/#/search` renders Search playground
- Refreshing any route stays on the correct page (HashRouter handles this automatically)

---

### Step 0.3 — Install TanStack Query

**Working directory:** `ui/`

```bash
npm install @tanstack/react-query
npm install @tanstack/react-query-devtools --save-dev
```

**Add `QueryClientProvider` to both app roots:**

In `ui/src/main.jsx`:
```jsx
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ReactQueryDevtools } from '@tanstack/react-query-devtools'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,       // 30s — config/project data is stable
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

root.render(
  <QueryClientProvider client={queryClient}>
    <HashRouter>
      <InferenceStackProvider>
        <ProductApp />
      </InferenceStackProvider>
    </HashRouter>
    <ReactQueryDevtools initialIsOpen={false} />
  </QueryClientProvider>
)
```

Repeat for `bench-main.jsx`.

**Create `ui/src/hooks/useApiQuery.js`** — a typed base for all query hooks:
```js
// Pattern for all data-fetching hooks in this project
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { request } from '../studio/api'

// Example — copy this pattern for every new hook
export function useProjects() {
  return useQuery({
    queryKey: ['projects'],
    queryFn: () => request('/api/projects'),
  })
}

export function useWorkspaceStructure() {
  return useQuery({
    queryKey: ['workspace', 'structure'],
    queryFn: () => request('/api/workspace/structure'),
  })
}
```

**Do NOT migrate existing components to TanStack Query yet.** That happens per-page during Layers 1–2. This step only installs the infrastructure.

**Done when:**
- `npm run dev` shows no errors
- React Query Devtools icon appears in the bottom-right corner of both apps
- A test `useQuery` call in any component returns data correctly

---

### Step 0.4 — Unify Toast to Sonner

**Problem:** Toast is implemented three ways:
- `KnowledgeBase.jsx` — custom fixed-top-right `<div>` with `useState`
- `Settings.jsx` → `settings-ui.jsx` `Toast` component
- `BenchModelLab.jsx` — error string in a red inline `<div>`

**Fix:**

1. Add `<Toaster />` from `sonner` to both app roots (`main.jsx` and `bench-main.jsx`), outside of all other providers but inside the body.

2. Replace every toast pattern with:
```js
import { toast } from 'sonner'
toast.success('Index complete')
toast.error('Upload failed: file too large')
toast.loading('Indexing documents...')
```

3. Delete the local `Toast` component from `settings-ui.jsx`.
4. Remove the custom toast state from `KnowledgeBase.jsx`.
5. Remove the inline error div from `BenchModelLab.jsx`.

**Done when:**
- No component has its own toast state
- All user notifications use `toast.*` from sonner
- `settings-ui.jsx` no longer exports `Toast`

---

### Step 0.5 — Add React Error Boundaries

**Create `ui/src/components/ErrorBoundary.jsx`:**
```jsx
import React from 'react'

export class ErrorBoundary extends React.Component {
  state = { error: null }
  static getDerivedStateFromError(error) { return { error } }
  render() {
    if (this.state.error) {
      return (
        <div className="p-6 text-red-600 bg-red-50 rounded-lg m-4">
          <p className="font-semibold">Something went wrong in this section.</p>
          <p className="text-sm mt-1 text-red-500">{this.state.error.message}</p>
          <button
            className="mt-3 text-sm underline"
            onClick={() => this.setState({ error: null })}
          >
            Try again
          </button>
        </div>
      )
    }
    return this.props.children
  }
}
```

Wrap every top-level route component with `<ErrorBoundary>`:
```jsx
<Route path="/builder" element={
  <ErrorBoundary><PlatformBuilderPage /></ErrorBoundary>
} />
```

**Done when:** Every route in both apps is wrapped. A thrown error in one tab does not crash the other tabs.

---

## 8. Layer 1 — Critical Wiring

These are features that are **partially or fully built** but not connected. Each item is a wiring task, not a build task. Do not rewrite — connect.

---

### L1.1 — Wire streaming answer in Search.jsx

**File:** `ui/src/pages/Search.jsx`  
**What exists:** `ui/src/studio/stream-generate.js` — SSE reader that calls `/api/generate/stream` and fires `onToken(text)` and `onDone(result)` callbacks.  
**What is missing:** The answer textarea in `Search.jsx` waits for the full response before rendering. It is not wired to consume `onToken`.

**How to fix:**

1. Replace the current generate call in `Search.jsx` with:
```js
import { streamGenerate } from '../studio/stream-generate'

const [streamedAnswer, setStreamedAnswer] = useState('')
const [isStreaming, setIsStreaming] = useState(false)

async function handleGenerate(question) {
  setStreamedAnswer('')
  setIsStreaming(true)
  await streamGenerate({
    question,
    maxResults: 5,
    filters: activeFilters,
    onToken: (token) => setStreamedAnswer(prev => prev + token),
    onDone: (result) => {
      setIsStreaming(false)
      setSources(result.sources)
      setResults(result.results)
    },
    onError: (err) => {
      setIsStreaming(false)
      toast.error(err.message)
    },
  })
}
```

2. Render `streamedAnswer` in the answer area with a blinking cursor while `isStreaming=true`.

3. Show sources from the `onDone` result below the answer.

**Done when:** Typing a question and submitting shows tokens appearing character-by-character, not a blank box followed by a full response.

---

### L1.2 — Wire IngestProgressBar

**Files:** `ui/src/components/IngestProgressBar.jsx`, `ui/src/pages/builder/LibraryOperate.jsx`, `ui/src/pages/KnowledgeBase.jsx`

**What exists:** `IngestProgressBar.jsx` accepts `{ phase, completed, total, status }` props and renders a labeled progress bar.  
**What is missing:** Neither `LibraryOperate` nor `KnowledgeBase` pass job progress to it. Both poll `GET /api/ingest/job` but don't wire the `progress` field.

**How to fix:**

The job poll response includes:
```json
{
  "running": true,
  "status": "running",
  "progress": { "phase": "embedding", "completed": 14, "total": 50 }
}
```

Pass `job.progress` as props to `<IngestProgressBar>`. Show the component when `job.running === true`, hide when `running === false`.

For bench: repeat the same for `KnowledgeBase.jsx` using `GET /api/bench/ingest/job`.

**Done when:** Starting an ingest shows a progress bar that updates as chunks are processed.

---

### L1.3 — Wire CopyButton to answer areas

**Files:** `ui/src/components/CopyButton.jsx`, `ui/src/pages/Search.jsx`, `ui/src/pages/builder/OperateGeneratePreview.jsx`

**What exists:** `CopyButton.jsx` accepts a `text` prop and copies it to clipboard on click.  
**What is missing:** Neither answer area imports or renders it.

**How to fix:**
```jsx
import CopyButton from '../../components/CopyButton'
// In the answer section:
<div className="relative">
  <div className="...answer text...">{answer}</div>
  <CopyButton text={answer} className="absolute top-2 right-2" />
</div>
```

**Done when:** A copy icon appears on the answer card; clicking it copies the full answer to clipboard and shows a brief "Copied!" tooltip.

---

### L1.4 — Wire QueryHistoryList

**Files:** `ui/src/hooks/useQueryHistory.js`, `ui/src/components/QueryHistoryList.jsx`, `ui/src/pages/Search.jsx`, `ui/src/pages/studio/StudioTryConnect.jsx`

**What exists:** `useQueryHistory` hook stores/retrieves last 10 queries from localStorage. `QueryHistoryList` renders them as clickable chips.

**What is missing:** Neither `Search.jsx` nor `StudioTryConnect.jsx` calls `useQueryHistory` or renders `QueryHistoryList`.

**How to fix:**
```jsx
const { history, push: pushToHistory } = useQueryHistory()

// After a successful search:
pushToHistory(query)

// In render:
<QueryHistoryList
  history={history}
  onSelect={(q) => setQuery(q)}
/>
```

**Done when:** Previous queries appear as clickable chips above the query input; clicking one fills the input.

---

### L1.5 — Wire scopeNodeId to StudioTryConnect

**Files:** `ui/src/pages/builder/LibraryOperate.jsx`, `ui/src/pages/studio/StudioTryConnect.jsx`

**Problem:** `StudioTryConnect` accepts a `scopeNodeId` prop that enables scoped multi-library search via `POST /api/workspace/search`. `LibraryOperate` never passes this prop, so it is always `undefined` and scoped search is permanently disabled.

**How to fix:**

In `LibraryOperate.jsx`:
1. Call `GET /api/workspace/structure` on mount (use TanStack Query).
2. Find the node in the tree whose `project_id` matches the current library's `project_id`.
3. Pass that node's `parent_id` as `scopeNodeId` to `StudioTryConnect`:
```jsx
const { data: structure } = useWorkspaceStructure()

const parentNodeId = useMemo(() => {
  if (!structure || !projectId) return null
  const node = structure.structure.nodes?.find(n => n.project_id === projectId)
  return node?.parent_id ?? null
}, [structure, projectId])

<StudioTryConnect scopeNodeId={parentNodeId} ... />
```

**Done when:** The "Search all collections under this node" checkbox in the Try & connect section triggers a call to `POST /api/workspace/search` (visible in Network tab), not `POST /api/projects/:id/test-search`.

---

### L1.6 — Fix API shape guards (prevent runtime crashes)

These are known quirks from the API audit that the UI must handle. Do them all in one pass.

**Fix 1 — `POST /api/builder/libraries/:id/apply` 400 error:**  
File: `ui/src/studio/builder-api.js` in the `applyLibraryDesign` function.
```js
// When the API returns 400, detail is a JSON-string, not a dict
catch (err) {
  let message = err.message
  try { message = JSON.parse(err.message).message ?? message } catch {}
  throw new Error(message)
}
```

**Fix 2 — `POST /api/bench/generate` inconsistent response:**  
File: `ui/src/studio/bench-api.js` in the `benchGenerate` function.  
Add defaults: `result.generation_ms ?? 0`, `result.message ?? ''` before using either field.

**Fix 3 — `POST /api/projects/:id/test-search` slim result shape:**  
File: `ui/src/pages/studio/StudioTryConnect.jsx` and anywhere `test-search` results are rendered.  
Add a normalizer:
```js
function normalizeResult(r) {
  return {
    document: r.document,
    source: r.source,
    rerank_score: r.score ?? r.rerank_score ?? 0,
    doc_type: r.doc_type ?? '—',
    page: r.page ?? null,
    chunk_id: r.chunk_id ?? null,
  }
}
```

**Done when:** All three fixes are in place and no console errors appear when triggering each path.

---

## 9. Layer 2 — Missing MVP Surfaces

These screens do not exist and must be built. Each item has a layout description, all API calls, and done criteria.

---

### L2.1 — Collection CRUD in Platform Builder

**Screen:** P1a (Structure Editor, panel inside Platform Builder)  
**Where it goes:** Inside `BlockInspector.jsx` when the Organization block is selected

**What to build:**

The `StructureTree`, `StructureToolbar`, and `StructureNodePanel` components already exist in `ui/src/pages/studio/`. Import them directly.

1. In `BlockInspector.jsx`, when `selectedBlock.type === 'structure'` (or the Organization block type constant), render:
```jsx
<div className="space-y-4">
  <OrgNameForm />           {/* existing: org name + storage profile */}
  <Separator />
  <h3 className="text-sm font-medium text-slate-700">Organization Structure</h3>
  <StructureToolbar
    selectedNode={selectedNode}
    onAdd={handleAddNode}
    onRename={handleRenameNode}
    onDelete={() => setDeleteModalOpen(true)}
  />
  <StructureTree
    nodes={workspaceNodes}
    selectedId={selectedNode?.id}
    onSelect={setSelectedNode}
    onMove={handleMoveNode}
  />
  {selectedNode && (
    <StructureNodePanel
      node={selectedNode}
      onSave={handleUpdateNode}
    />
  )}
  <DeleteNodeDialog
    open={deleteModalOpen}
    node={selectedNode}
    onConfirm={handleDeleteNode}
    onClose={() => setDeleteModalOpen(false)}
  />
</div>
```

2. All mutations use TanStack Query `useMutation`:
```js
const addNode = useMutation({
  mutationFn: ({ type, display_name, parent_id }) =>
    request('/api/workspace/structure/nodes', {
      method: 'POST',
      body: JSON.stringify({ type, display_name, parent_id }),
    }),
  onSuccess: () => queryClient.invalidateQueries(['workspace', 'structure']),
  onError: (err) => toast.error(err.message),
})
```

3. **Form validation for `project_id`:** When creating a collection node, the `project_id` field must match `^[a-z0-9][a-z0-9_-]{0,63}$`. Show inline validation error if it does not.

4. **Inherited tags indicator:** In `StructureNodePanel`, show `default_tags` from ancestor nodes as read-only badges labeled "Inherited from [parent name]".

5. **Delete confirmation dialog** must show cascade options:
   - "Remove from tree only" (soft delete, `cascade=false, hard_project=false`)
   - "Remove and archive documents" (soft delete, `cascade=true, hard_project=false`)
   - "Remove and permanently delete" (hard delete, `cascade=true, hard_project=true`, red destructive button)

**Done when:**
- A new division/team/collection can be created under any parent
- A node can be renamed inline or via the panel
- Drag-and-drop in `StructureTree` triggers a move via `POST /api/workspace/structure/nodes/:id/move`
- Delete with all three cascade options works
- The workspace tree reflects changes immediately (cache invalidated on each mutation)

---

### L2.2 — End-User Query Interface (Screen P5)

**Screen:** P5 — `/query`  
**New file:** `ui/src/pages/QueryPage.jsx`

**Layout (top to bottom):**
```
┌─────────────────────────────────────────┐
│  [Collection/Scope picker dropdown]      │
│  [Expand filters ▾]  (collapsed by default)
│                                          │
│  ┌─────────────────────────────────┐    │
│  │  Ask a question...              │    │
│  └─────────────────────────────────┘    │
│  [Search]                                │
│                                          │
│  Recent: [query chip] [query chip]       │
│                                          │
│  ── Answer ──────────────────────────── │
│  [Generating... skeleton / streamed text]│
│  [Copy button]                           │
│                                          │
│  Sources: doc.pdf · manual.docx         │
│                                          │
│  ── Passages ──── (collapsible) ──────── │
│  [chunk card] [chunk card] ...           │
└─────────────────────────────────────────┘
```

**Key implementation notes:**

1. The collection/scope picker must support two modes:
   - **Single library** — calls `POST /api/generate/stream` for answer, `POST /api/projects/:id/test-search` for retrieval-only
   - **Scope node** — calls `POST /api/workspace/search` for retrieval-only (no generation stream for scoped yet — note this)

2. Filters section (collapsible `<Sheet>` or accordion):
   - Team, Year, Category, Business Unit — each a `<MetadataFilterSelect>` populated from `GET /api/projects/:id/metadata-values?field=:field`
   - Source file — free text input or select from known sources

3. Streaming is handled by `stream-generate.js`. Tokens append to a `useState('')` answer string.

4. **Sources display** — the `sources` field in the `onDone` result is `list[str]` (filenames). Render each as a badge:
```jsx
{sources.map(s => <Badge key={s} variant="secondary">{s}</Badge>)}
```

5. **Empty/no-match state** — when `status === 'no_match'`, show:
   - "No relevant passages found for this question."
   - Suggestions: "Try rephrasing the question" or "Check that documents are indexed."

6. **KB not ready state** — when `GET /api/health` returns `db_ready: false`:
   - Show a `StatusStrip`-style warning: "Knowledge base is not indexed. Go to Libraries to upload and index documents."
   - Disable the query input

**Done when:**
- The `/query` route renders without operator controls visible
- Typing a question and submitting streams the answer token by token
- Sources are shown below the answer
- The collection picker correctly switches between single-library and scoped mode
- The "Search" tab appears in ProductApp's navigation

---

### L2.3 — Prompt Template Library

**Screens:**
- Template picker in `GeneratorPanel.jsx` (Layer 2, inside Library Pipeline)
- Templates management page at `/settings/templates`

**Part A — Template picker in GeneratorPanel**

In `GeneratorPanel.jsx`, add a "Select template" button above the system prompt textarea:

```jsx
<Button variant="outline" size="sm" onClick={() => setTemplatePickerOpen(true)}>
  Select template
</Button>
<Sheet open={templatePickerOpen} onOpenChange={setTemplatePickerOpen}>
  <SheetContent>
    <SheetHeader>
      <SheetTitle>Prompt Templates</SheetTitle>
    </SheetHeader>
    <TemplatePickerList
      onSelect={(template) => {
        setSystemPrompt(template.answer_system)
        setUserTemplate(template.user_template)
        setTemplatePickerOpen(false)
      }}
    />
  </SheetContent>
</Sheet>
```

`TemplatePickerList` uses `GET /api/prompt-templates` to list templates and `GET /api/prompt-templates/:id` to load full content on selection.

**Part B — Templates management page**

New file: `ui/src/pages/TemplatesPage.jsx`  
Route: `/settings/templates`  
Accessible via a "Prompt templates" link in the Settings page sidebar.

Layout:
```
Templates                          [+ New template]

┌──────────────────────────┐
│ RFP Response   [built-in] │
│ General Q&A    [built-in] │
│ My Custom QA   [edit][del]│
└──────────────────────────┘

[Selected template editor panel]
  Label: [input]
  Domain: [input]
  System prompt: [textarea]
  User template: [textarea — must contain {{question}}]
  [Save]  [Save as new]  [Cancel]
```

Validations:
- `user_template` must contain `{{question}}` — show inline error if not
- `id` must be `1-64 chars` — auto-generate from label (lowercase, spaces → underscores) on new template

**API calls:**
- `GET /api/prompt-templates` — list
- `GET /api/prompt-templates/:id` — load for edit
- `POST /api/prompt-templates` — create/save
- `DELETE /api/prompt-templates/:id` — delete (only user templates, not builtins)
- Built-in templates have `is_builtin: true` — hide delete button, show edit-as-copy button

**Done when:**
- Templates page lists all templates (built-ins labeled as such)
- New templates can be created with working validation
- Built-in templates cannot be deleted
- Selecting a template in GeneratorPanel fills both prompt fields

---

### L2.4 — Model Download UI

**New section:** Inside Platform Settings page (`/settings`)  
**New file:** `ui/src/pages/settings/ModelsPanel.jsx`

Layout:
```
Local Models                    [Refresh]

┌────────────────────────────────────────────┐
│ BAAI/bge-small-en-v1.5                     │
│ 384 dims · 8 GB RAM · Standard             │
│ ✅ Installed                               │
├────────────────────────────────────────────┤
│ BAAI/bge-base-en-v1.5                      │
│ 768 dims · 12 GB RAM · High quality        │
│ [Download]                                 │
├────────────────────────────────────────────┤
│ BAAI/bge-reranker-base                     │
│ Reranker · cross-encoder                   │
│ ✅ Installed                               │
└────────────────────────────────────────────┘
```

**Implementation notes:**

1. Model list comes from `GET /api/builder/models?role=embedding&source=offline` and `GET /api/builder/models?role=reranking&source=offline`. Merge both lists.

2. Installed status comes from `GET /api/models/local` — cross-reference by `model_id`.

3. The "Download" button triggers `POST /api/models/download` with `{ model_id }`. Show a `<Progress>` component during download (indeterminate — the API does not report download progress, it is a blocking call). Use `toast.loading('Downloading model...')` → `toast.success()` on completion.

4. After a successful download, invalidate `['models', 'local']` query so the installed status refreshes.

5. Installed models show a green `✅ Installed` badge (use `<Badge variant="success">`).

**API calls:**
- `GET /api/builder/models?source=offline` — full model catalog
- `GET /api/models/local` — which models are installed
- `POST /api/models/download` — trigger download
- `DELETE /api/models/local/:model_id` — uninstall (confirm dialog before action)

**Done when:**
- Models panel shows catalog with installed/not-installed status
- Download button triggers download and updates status on completion
- Uninstall works with confirmation

---

### L2.5 — Product Settings Fully Wired

**File:** `ui/src/pages/product/ProductSettings.jsx`  
**Current state:** Thin wrapper around `Settings.jsx` with a description paragraph. `Settings.jsx` is fully built.

**What to add:**

1. The existing `Settings.jsx` component renders in full — keep it.
2. Add a left sidebar to the settings page with sections:
   - "Inference & retrieval" → existing `Settings.jsx`
   - "Local models" → `ModelsPanel` (L2.4)
   - "Prompt templates" → links to `/settings/templates` route (L2.3)
3. Use `<Tabs>` from shadcn/ui to switch between sections within the settings route.

No logic changes to `Settings.jsx` itself — it already calls `/api/config` correctly.

**Done when:**
- Settings tab in ProductApp shows all three sections
- Switching sections does not trigger a page reload
- All existing settings save/restart/reload behaviors still work

---

## 10. Layer 3 — Polish

These improve quality but do not block the MVP. Do them after Layer 2 is complete.

| ID | Task | File(s) | Notes |
|----|------|---------|-------|
| L3.1 | Benchmark result persistence | `pages/Benchmark.jsx` | `localStorage` autosave on every row append; load on mount |
| L3.2 | Log panel text search | `components/LogPanel.jsx` | Add a text `<Input>` that filters buffered entries by message substring |
| L3.3 | Log panel download | `components/LogPanel.jsx` | "Download" button exports buffer as `logs.jsonl` via `Blob` + `<a download>` |
| L3.4 | Benchmark quality scoring | `pages/Benchmark.jsx` | Add pass/fail/partial toggle per row; include in CSV export |
| L3.5 | Canvas node position persistence | `pages/builder/PlatformBuilder.jsx`, `LibraryBuilder.jsx` | Store node positions in `localStorage` keyed by `design_version`; restore on mount instead of using `PLATFORM_BLOCKS` constants |
| L3.6 | Answer citations display | `pages/QueryPage.jsx`, `pages/Search.jsx` | `sources` field is already in API response; render as `<Badge>` list below answer |
| L3.7 | Onboarding wizard flow | `components/ProductOnboarding.jsx` | Mount `RagStudio.jsx` as a guided flow triggered from the "Getting started" banner; each step opens the relevant Platform Builder or Libraries panel |
| L3.8 | Retrieval audit log viewer | New: `pages/settings/AuditLogPanel.jsx` | `GET /api/logs/audit?limit=100`; table with query, timestamp, top score |
| L3.9 | Health-aware UI warnings | `ProductApp.jsx` | Poll `GET /api/health` every 30s; show a banner if `db_ready=false` or `reranker_ready=false` |
| L3.10 | Duplicate project with tree node | `pages/builder/PlatformBuilder.jsx` | `POST /api/projects/:id/duplicate` → then add workspace node for the duplicate |

---

## 11. API Quick Reference

Every API call the UI makes. Grouped by screen/feature. Full contract in the API audit.

### Health
| Call | Method | URL | Use |
|------|--------|-----|-----|
| Health check | GET | `/api/health` | KB + model readiness |
| System status | GET | `/api/status` | Detailed source file list |

### Search & Generate
| Call | Method | URL | Body | Notes |
|------|--------|-----|------|-------|
| Search | POST | `/api/search` | `{query, max_results, filter_*}` | Returns `ChunkResult[]` |
| Generate | POST | `/api/generate` | `{question, max_results, filter_*}` | Full answer |
| Stream generate | POST | `/api/generate/stream` | Same as generate | SSE — use `stream-generate.js` |
| RFP fill | POST | `/api/rfp/fill` | `{questions[], max_results_per_question}` | Batch retrieval, no LLM |

### Projects
| Call | Method | URL | Notes |
|------|--------|-----|-------|
| List projects | GET | `/api/projects` | Includes `active_project_id` |
| Get project | GET | `/api/projects/:id` | Full manifest + issues |
| Create project | POST | `/api/projects` | `{project_id, display_name, search_stack}` |
| Update project | PATCH | `/api/projects/:id` | `{display_name, search_stack, corpus, ingest, chunking}` |
| Delete project | DELETE | `/api/projects/:id?hard=true` | |
| Apply manifest | POST | `/api/projects/:id/apply` | ⚠️ 400 `detail` is JSON-string |
| Test search | POST | `/api/projects/:id/test-search` | ⚠️ Slim result shape (no `vector_score`, `doc_type`, `page`) |
| Duplicate | POST | `/api/projects/:id/duplicate` | `{new_project_id, display_name}` |
| Metadata values | GET | `/api/projects/:id/metadata-values?field=team` | `field` must be one of: `team, doc_year, corpus_type, business_unit, source, doc_type` |
| MCP snippet | GET | `/api/projects/:id/mcp-snippet` | Returns `{snippet, text}` |
| Troubleshoot | GET | `/api/projects/:id/troubleshoot?q=` | |
| Preview chunks | POST | `/api/projects/:id/preview` | Multipart, single file |
| Restore archived | POST | `/api/projects/:id/restore` | |
| List archived | GET | `/api/projects/archived` | |

### Ingest (Product)
| Call | Method | URL | Notes |
|------|--------|-----|-------|
| Upload files | POST | `/api/ingest/upload` | Multipart, multiple files |
| List staged | GET | `/api/ingest/files` | |
| Start ingest | POST | `/api/ingest/start` | `{formats, clean_first, use_inprocess}` |
| Job status | GET | `/api/ingest/job` | Poll this for progress |
| Delete file | DELETE | `/api/ingest/files/:filename` | |
| Clean index | POST | `/api/ingest/clean` | Wipes everything |
| Reload | POST | `/api/ingest/reload` | Rebinds vectorstore without re-indexing |

### Workspace
| Call | Method | URL | Notes |
|------|--------|-----|-------|
| Get structure | GET | `/api/workspace/structure` | Full tree |
| Create node | POST | `/api/workspace/structure/nodes` | `{type, display_name, parent_id, project_id?, search_stack?}` |
| Update node | PATCH | `/api/workspace/structure/nodes/:id` | `{display_name?, default_tags?, sort_order?}` |
| Move node | POST | `/api/workspace/structure/nodes/:id/move` | `{parent_id?, sort_order?}` |
| Delete node | DELETE | `/api/workspace/structure/nodes/:id?cascade=&hard_project=` | |
| Update org | PATCH | `/api/workspace/organization` | `{display_name?, storage_profile?}` |
| Scoped search | POST | `/api/workspace/search` | `{query, scope_node_id, max_results, filter_*}` |
| Storage profiles | GET | `/api/workspace/storage-profiles` | |

### Builder
| Call | Method | URL | Notes |
|------|--------|-----|-------|
| Get platform design | GET | `/api/builder/platform/design` | |
| Save platform design | PUT | `/api/builder/platform/design` | `{design}` + `?compile=true` |
| Compile platform | POST | `/api/builder/platform/design/compile` | |
| Get library design | GET | `/api/builder/libraries/:id/design` | |
| Save library design | PUT | `/api/builder/libraries/:id/design` | `{design}` + `?compile=true` |
| Apply library | POST | `/api/builder/libraries/:id/apply` | ⚠️ 400 `detail` is JSON-string |
| Get prompts | GET | `/api/builder/libraries/:id/prompts` | |
| Save prompts | PUT | `/api/builder/libraries/:id/prompts` | `{answer_system, user_template}` |
| Generate preview | POST | `/api/builder/libraries/:id/generate-preview` | `{question, max_results}` |
| List models | GET | `/api/builder/models?source=offline` | |
| List credentials | GET | `/api/builder/credentials` | |
| Save credential | POST | `/api/builder/credentials` | `{label, provider, api_key, base_url?, credential_id?}` |
| Delete credential | DELETE | `/api/builder/credentials/:id` | |
| Test credential | POST | `/api/builder/credentials/:id/test` | |

### Config
| Call | Method | URL | Notes |
|------|--------|-----|-------|
| Get config | GET | `/api/config` | All allowed keys |
| Update config | PUT | `/api/config` | `{updates: {key: value}}` — returns `restart_required` |
| Restart | POST | `/api/config/restart` | Exits process with code 3 |

### Templates
| Call | Method | URL | Notes |
|------|--------|-----|-------|
| List templates | GET | `/api/prompt-templates` | `{id, label, domain, is_builtin}[]` |
| Get template | GET | `/api/prompt-templates/:id` | Full content with prompts |
| Save template | POST | `/api/prompt-templates` | `{id, label, domain, answer_system, user_template}` |
| Delete template | DELETE | `/api/prompt-templates/:id` | Cannot delete builtins |

### Models
| Call | Method | URL | Notes |
|------|--------|-----|-------|
| List installed | GET | `/api/models/local` | |
| Model status | GET | `/api/models/local/:model_id/status` | `{installed: bool}` |
| Download model | POST | `/api/models/download` | `{model_id}` — blocking call |
| Delete model | DELETE | `/api/models/local/:model_id` | |

### Providers
| Call | Method | URL | Notes |
|------|--------|-----|-------|
| List provider models | POST | `/api/providers/models` | `{base_url, api_key}` — never throws, check `reachable` field |
| List Gemini models | POST | `/api/providers/gemini-models` | `{api_key, kind}` |

### Logs
| Call | Method | URL | Notes |
|------|--------|-----|-------|
| Live log stream | GET | `/api/logs/stream` | SSE — use `EventSource`. Each event is `{time, level, module, message}` |
| Audit log | GET | `/api/logs/audit?limit=100` | Returns last N retrieval audit entries |

---

## 12. Known API Quirks — Handle These Everywhere

These are bugs or inconsistencies in the API that the UI must defend against. Do not assume they will be fixed in the backend before the UI ships.

| ID | Where | Problem | UI fix |
|----|-------|---------|--------|
| Q1 | `POST /api/builder/libraries/:id/apply` | 400 `detail` is a **JSON-string**, not a dict | `try { JSON.parse(err.detail) } catch { use err.detail as-is }` |
| Q2 | `POST /api/bench/generate` | `generation_ms` missing when `status=no_match`; `message` missing when `status=ok` | Always access as `result.generation_ms ?? 0` and `result.message ?? ''` |
| Q3 | `POST /api/projects/:id/test-search` | Returns `{document, source, score}` not full `ChunkResult` | Normalize with `normalizeResult()` (see L1.6) |
| Q4 | `PUT /api/config` | Response has both `changed_keys` and `updated` (identical fields) | Use `changed_keys`, ignore `updated` |
| Q5 | `POST /api/providers/models` | Never returns HTTP error — always 200 | Check `reachable === false` and display `error` field |
| Q6 | `POST /api/providers/gemini-models` | Same — never throws | Same — check `reachable` |
| Q7 | `POST /api/generate` | No `response_model` on FastAPI route — response shape is not validated server-side | Always guard `result.answer ?? null`, `result.sources ?? []`, `result.results ?? []` |
| Q8 | `POST /api/rfp/upload` | `max_results_per_question` query param is accepted but completely ignored | Do not show this param in the UI — it does nothing |
| Q9 | `DELETE /api/workspace/structure/nodes/:id` | A `DeleteNodeRequest` Pydantic model exists but is **not used** — params are query params, not body | Pass `cascade` and `hard_project` as query params: `?cascade=true&hard_project=false` |
| Q10 | `POST /api/projects` | `template` field is accepted but silently dropped | Do not expose `template` selection in create project form until backend implements it |
| Q11 | `GET /api/ingest/files` | Response shape is not in `api/models.py` — comes from `source_catalog` internal function | Treat as `dict`; access specific keys defensively with `?.` |

---

## 13. Component Inventory

### Existing components — keep and use

| Component | Path | Use in |
|-----------|------|--------|
| `LogPanel` | `components/LogPanel.jsx` | ProductApp bottom (always visible) |
| `CopyButton` | `components/CopyButton.jsx` | Answer areas (L1.3) |
| `IngestProgressBar` | `components/IngestProgressBar.jsx` | LibraryOperate, KnowledgeBase (L1.2) |
| `QueryHistoryList` | `components/QueryHistoryList.jsx` | Search.jsx, StudioTryConnect (L1.4) |
| `ProductOnboarding` | `components/ProductOnboarding.jsx` | Libraries hub (keep as-is) |
| `StructureTree` | `pages/studio/StructureTree.jsx` | Platform Builder org block (L2.1) |
| `StructureToolbar` | `pages/studio/StructureToolbar.jsx` | Platform Builder org block (L2.1) |
| `StructureNodePanel` | `pages/studio/StructureNodePanel.jsx` | Platform Builder org block (L2.1) |
| `MetadataFilterSelect` | `pages/studio/MetadataFilterSelect.jsx` | QueryPage, StudioTryConnect |
| `StudioTryConnect` | `pages/studio/StudioTryConnect.jsx` | LibraryOperate (with fixed scopeNodeId) |
| `StatusStrip` | `pages/studio/StatusStrip.jsx` | Library operate header |
| `IngestProgressBar` | `components/IngestProgressBar.jsx` | Ingest job polling |
| `useQueryHistory` | `hooks/useQueryHistory.js` | Search.jsx, QueryPage.jsx |

### shadcn/ui components — new, added in Layer 0

All land in `ui/src/components/ui/`. Import with `@/components/ui/button` etc.

| Component | Used for |
|-----------|---------|
| `Button` | Every action button — replaces 40+ inline `className="px-3 py-1.5..."` |
| `Input` | All text inputs |
| `Textarea` | System prompt, user template, query input |
| `Dialog` | Delete confirmations, credential forms, template edit |
| `Sheet` | Template picker, node detail panel on mobile |
| `Select` | All dropdowns (LLM model, embedding model, stack picker) |
| `Badge` | Indexed status, built-in template label, inherited tags |
| `Progress` | Ingest progress bar (replaces `IngestProgressBar` long-term) |
| `Tabs` | Settings sub-sections |
| `DropdownMenu` | Library action menu (duplicate, delete, export) |
| `Form` + `Label` | All form fields with validation |
| `Sonner` | All toasts |
| `Table` | Benchmark results, file list |
| `Tooltip` | Info icons, truncated text |

### New components to create

| Component | Path | Layer | Purpose |
|-----------|------|-------|---------|
| `ErrorBoundary` | `components/ErrorBoundary.jsx` | L0.5 | Per-route crash isolation |
| `TemplatePickerList` | `components/TemplatePickerList.jsx` | L2.3 | Template browser inside Sheet |
| `ModelsPanel` | `pages/settings/ModelsPanel.jsx` | L2.4 | Model catalog + download |
| `TemplatesPage` | `pages/TemplatesPage.jsx` | L2.3 | Templates management |
| `QueryPage` | `pages/QueryPage.jsx` | L2.2 | End-user query interface |
| `DeleteNodeDialog` | `pages/builder/DeleteNodeDialog.jsx` | L2.1 | Cascade delete confirmation |

---

## 14. Design Tokens

The existing app uses raw Tailwind classes scattered throughout. Do not refactor everything at once — apply these token rules only to **new components** you write in Layers 1–3.

### Color usage (map to shadcn CSS variables)

| Usage | Old Tailwind class | shadcn variable | New class |
|-------|--------------------|-----------------|-----------|
| Primary actions | `bg-indigo-600 text-white` | `--primary` | `bg-primary text-primary-foreground` |
| Destructive actions | `bg-red-600 text-white` | `--destructive` | `bg-destructive text-destructive-foreground` |
| Secondary actions | `bg-slate-800 text-white` | `--secondary` | `bg-secondary text-secondary-foreground` |
| Card backgrounds | `bg-white border border-slate-200` | `--card`, `--border` | `bg-card border` |
| Page background | `bg-slate-50` | `--background` | `bg-background` |
| Muted hints | `text-slate-500 text-sm` | `--muted-foreground` | `text-muted-foreground text-sm` |
| Selected/active | `bg-indigo-50 border-indigo-200` | `--accent` | `bg-accent border-accent` |
| Success | `text-emerald-600`, `bg-emerald-50` | Keep as Tailwind — no shadcn semantic |
| Warning | `text-amber-600`, `bg-amber-50` | Keep as Tailwind |
| Error | `text-red-600`, `bg-red-50` | `--destructive` or keep as Tailwind |

### Typography (do not change existing, apply to new code)

```
text-sm          — default body text
text-xs          — hints, timestamps, metadata
text-base        — emphasized body
text-lg font-semibold  — section headings
text-xl font-bold      — page titles
font-mono text-xs      — code, IDs, chunk text
```

### Layout constants (new pages)

```
Page max-width:       max-w-5xl mx-auto px-6 py-6
Card padding:         p-4 (sm) or p-6 (lg)
Section gap:          space-y-6
Form field gap:       space-y-4
Inline button gap:    gap-2
```

---

## 15. Data Fetching Pattern

### Standard read (useQuery)

```js
// ui/src/hooks/useProjects.js
import { useQuery } from '@tanstack/react-query'
import { request } from '../studio/api'

export function useProjects() {
  return useQuery({
    queryKey: ['projects'],
    queryFn: () => request('/api/projects'),
    staleTime: 30_000,
  })
}

// In a component:
const { data, isLoading, error } = useProjects()
if (isLoading) return <Skeleton />
if (error) return <ErrorMessage error={error} />
```

### Standard write (useMutation)

```js
// ui/src/hooks/useCreateNode.js
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { request } from '../studio/api'

export function useCreateNode() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body) => request('/api/workspace/structure/nodes', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workspace', 'structure'] })
      toast.success('Node created')
    },
    onError: (err) => toast.error(err.message),
  })
}

// In a component:
const createNode = useCreateNode()
<Button
  disabled={createNode.isPending}
  onClick={() => createNode.mutate({ type: 'team', display_name: name, parent_id: parentId })}
>
  {createNode.isPending ? 'Creating...' : 'Create'}
</Button>
```

### Polling pattern (ingest job)

```js
const { data: job } = useQuery({
  queryKey: ['ingest', 'job', projectId],
  queryFn: () => request('/api/ingest/job'),
  refetchInterval: (query) => {
    // Poll every 1.5s while job is running, stop when done
    return query.state.data?.running ? 1500 : false
  },
})
```

### SSE streaming (logs, generate)

**Do not use TanStack Query for SSE.** Use the existing `EventSource` pattern for `LogPanel` and the existing `stream-generate.js` for answer streaming. These are correct and should not be replaced.

---

## 16. MVP Scope Checklist

From `PRODUCT_VISION.md §12`. Use this to track what is done.

| Feature | Status | Layer |
|---------|--------|-------|
| Platform Builder canvas | ✅ Done | — |
| Library Pipeline canvas | ✅ Done | — |
| Fully free organizational hierarchy | ✅ Backend done | L2.1 |
| **Collection CRUD (create/rename/move/delete)** | ❌ Missing in UI | L2.1 |
| Document upload and ingestion | ✅ Done | — |
| Hybrid search | ✅ Done | — |
| Answer generation | ✅ Done (not streamed) | L1.1 |
| **Prompt template system (create/edit/assign)** | ⚠️ Partial (textareas only) | L2.3 |
| RFP Response built-in template | ✅ Done (backend) | — |
| General Q&A built-in template | ✅ Done (backend) | — |
| Local HuggingFace models | ✅ Done (backend) | L2.4 |
| Cloud model provider credentials | ✅ Done | — |
| Ollama integration | ✅ Done (backend) | — |
| **Scoped search across hierarchy nodes** | ⚠️ Unwired in UI | L1.5 |
| MCP server for assistant integration | ✅ Done | — |
| **Product UI query interface** | ❌ Missing as clean surface | L2.2 |
| ChromaDB vector storage | ✅ Done | — |
| Bench tool (isolated) | ✅ Done | — |
| Streaming answer display | ❌ Not wired | L1.1 |
| Ingest progress indicator | ❌ Not wired | L1.2 |
| Model download UI | ❌ Missing | L2.4 |

**MVP is done when all rows show ✅.**
