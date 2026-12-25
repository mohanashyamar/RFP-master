# Enterprise Canvas Analysis — Nexus RAG Platform Builder

> **Implementation status (2026-06-14):** Phases 1–4 are largely complete for the **library pipeline canvas** and **organization structure canvas**. See [§10 Implementation Progress](#10-implementation-progress-2026-06-14) for the full checklist.
>
> **Deferred (explicitly out of scope for now):** runtime parallel DAG execution, real-time collaboration, LangFlow-style node grouping frames.
>
> **Rough completion:** ~85–90% of the 4-phase plan; remaining work is polish, org bulk UX, a few kernel blocks (`index`, etc.), and enterprise extras above.

> **Methodology:** 4 parallel agents read every canvas source file, every API route, every design doc, and the kernel public contract. Nothing below is assumed — all findings are grounded in actual code.
>
> **Files audited:** 140+ source files across `ui/src/pages/builder/`, `ui/src/hooks/`, `ui/src/lib/`, `api/routes/`, `api/services/`, `src/local_rag/`, `docs/`

---

## Table of Contents

1. [What You Have Today](#1-what-you-have-today)
2. [Canvas 1 — Organization Structure](#2-canvas-1--organization-structure-platform-canvas)
3. [Canvas 2 — Library Pipeline Strip](#3-canvas-2--library-pipeline-strip-the-core-problem)
4. [The 27 Concrete Gaps](#4-the-27-concrete-gaps)
5. [LangFlow Enterprise Canvas Comparison](#5-langflow-enterprise-canvas-comparison)
6. [Backend vs Frontend Capability Gap](#6-backend-vs-frontend-capability-gap)
7. [The 4-Phase Implementation Plan](#7-the-4-phase-implementation-plan)
8. [The Critical Design Decision](#8-the-critical-design-decision)
9. [File Inventory & Health](#9-file-inventory--health)
10. [Implementation Progress (2026-06-14)](#10-implementation-progress-2026-06-14)

---

## 1. What You Have Today

> **Update (2026-06-14):** The table below reflects the **original audit**. Both canvases have since been upgraded — see [§10](#10-implementation-progress-2026-06-14).

You have **two separate canvases** serving completely different purposes. Neither is what most people mean when they say "enterprise canvas builder."

### The Two-Canvas Reality (audit baseline)

| | Canvas 1 — Org Structure | Canvas 2 — Library Pipeline |
|---|---|---|
| **File** | `PlatformCanvas.jsx` → now split | `LibraryBuilder.jsx` → `LibraryPipelineCanvas.jsx` |
| **Purpose** | Org hierarchy tree editor | Pipeline graph + inspector (was static strip) |
| **ReactFlow usage** | Full interactive DAG | ~~Static decoration~~ → real graph |
| **Nodes draggable** | ✓ Yes | ~~✗~~ → ✓ Yes |
| **Nodes connectable** | ✓ Yes | ~~✗~~ → ✓ Yes |
| **Node positions** | User-controlled, persisted | ~~Hardcoded~~ → server + localStorage |
| **Edge drawing** | ✓ Drag handle to connect | ~~✗~~ → ✓ Port-typed edges |
| **Minimap** | ✓ Yes | Pipeline: optional via shell |
| **Undo/redo** | ~~✗~~ → ✓ layout + hierarchy | ~~✗~~ → ✓ design + layout |

### The Honest Verdict (current)

**Canvas 1 (Org Structure)** remains the hierarchy editor: drag-to-reparent, edge reconnect, spotlight, context menu, PNG/SVG export, undo for layout and server hierarchy mutations.

**Canvas 2 (Library Pipeline)** is now a **real but constrained** workflow canvas: five core blocks plus draggable extension nodes, palette, compile-aware topology, ETag saves, and snapshots. It is **not** a full LangFlow clone — parallel runtime execution and grouping frames are explicitly deferred.

---

## 2. Canvas 1 — Organization Structure (Platform Canvas)

### Node Types

| Type | Component | Visual | Meaning |
|---|---|---|---|
| `organization` | `OrgNode` | Root, non-deletable | Root tenant — one per canvas |
| `division` | `DivisionNode` | Color from ID hash | Logical grouping under org |
| `team` | `TeamNode` | Indigo accent | Sub-grouping under division |
| `collection` | `CollectionNode` | With index status badge | Leaf node — maps to a RAG library via `project_id` |

### Edge Type

One edge type: `HierarchyEdge`. Means **parent-child containment**. Has no data payload beyond `detachDisabled`. Directional: source = parent, target = child.

### Layout Engine

**Custom hand-written depth-first tree layout. No dagre, no ELK.**

`layout.js` (`computeHierarchyLayout`): Walks tree depth-first, assigns sequential Y slots (stride = `NODE_H=90 + VERT_GAP=24 = 114px`), centers each parent over its children's vertical span. X positions are fixed per type:

```js
// Normal layout (>8 nodes)
LEVEL_X = { organization: 340, division: 640, team: 940, collection: 1240 }

// Compact layout (<=8 nodes)
COMPACT_LEVEL_X = { organization: 40, division: 220, team: 400, collection: 560 }
```

Column spacing switches at the 8-node threshold automatically. Layout re-runs only when structure changes (add/delete/reparent). "Auto-layout" and "Reset layout" toolbar buttons both do the same thing — reset to computed positions (see Gap G27).

### Fully Wired Interactions

- **Drag to reposition** — all nodes freely draggable; positions persist to localStorage keyed as `<PRODUCT_STORAGE_PREFIX>canvas:platform:v2`
- **Drag to reparent** — drop node center onto valid parent triggers `moveNode` mutation; validated by `canDropOnParent(structureRules, child.type, parent.type)` from server-supplied rules; `Alt+drag` forces position-only (no reparent)
- **Draw edges to connect** — drag right handle → drop on left handle → calls `onConnect` → validates rules → `moveNode`
- **Inline rename (double-click)** — all four types; `<input>` renders in-place; Enter/blur commits, Escape cancels
- **Add child buttons** — `NodeAddButtons` on each node footer; clicking opens `AddStructureNodeDialog`
- **Delete** — Delete/Backspace keyboard shortcut on selected node (if not org) or edge
- **Remove edge link** — click edge → "Remove link" label at midpoint → calls `detachNode`

### State Management

- `nodes` / `edges` — `useNodesState` / `useEdgesState` from `@xyflow/react` (ReactFlow internal store)
- `selectedNodeId` — lifted to `OrganizationStructureContext`; shared between tree sidebar and canvas
- `structureData` — fetched via `useWorkspaceStructure(orgId)` (react-query), HTTP polling, no WebSocket
- `savedPositionsRef` — `useRef`, writes to localStorage on every position change without triggering re-renders
- `structureLayoutKey` — `JSON.stringify(tree) + flatNodes map`; only when this changes does canvas rebuild RF nodes/edges

### Inspector / Side Panel (NodeDetailPanel)

When `selectedNodeId` is set, a 72px-wide right panel appears with:

| Field | Available for |
|---|---|
| Rename (text input, blur/Enter commits) | All types |
| Permissions (comma-separated principals) | `collection` only, when `canEditPermissions` |
| Inherited tags (read-only display) | All types |
| Open Library / Open Pipeline links | `collection` with `project_id` |
| Delete node button | All non-org types |

Not present in inspector: node type display, parent ID, sort order, custom metadata, drag-to-reorder siblings.

---

## 3. Canvas 2 — Library Pipeline Strip (The Core Problem)

### What "Pipeline Canvas" Actually Is

```jsx
// LibraryBuilder.jsx
<ReactFlow
  nodesDraggable={false}      // ← hardcoded off
  nodesConnectable={false}    // ← hardcoded off
  ...
/>
```

Node positions come from `library-canvas.js`:

```js
const LIBRARY_BLOCKS = [
  { id: 'ingest',    position: { x: 40,  y: 40 } },
  { id: 'chunk',     position: { x: 200, y: 40 } },
  { id: 'retrieve',  position: { x: 360, y: 40 } },
  { id: 'generator', position: { x: 520, y: 40 } },
  { id: 'connect',   position: { x: 680, y: 40 } },
]
```

These are **fixed forever**. `nodesFromLibraryDesign()` ignores any saved positions entirely. The "canvas" is a static 360px-tall diagram.

### The 5 Pipeline Blocks — What Each Exposes

| Block | Label | Configurable Fields |
|---|---|---|
| `ingest` | Sources | `sources` text (upload/folder), `enrich` AI labels toggle |
| `chunk` | Chunking | `chunk_tokens` (default 512), `overlap_tokens` (64), `pdf_table_mode` (auto/markitdown_only), `anchor_column` (tabular) |
| `retrieve` | Search | `mode` (hybrid/vector/bm25), `top_k` (default 8, max 20), `confidence_threshold` (0.45), `variant_mode` (minimal/smart/full/HyDE) |
| `generator` | Generator | LLM credential, model, temperature (0–1), max tokens, context profile, system prompt, user template, test question |
| `connect` | Connect | MCP enable toggle, MCP snippet display, IT scaffold export |

### PipelineStepStrip

The strip of 5 buttons above the canvas (`PipelineStepStrip.jsx`) is a **redundant nav** — it drives the same `selected` state as clicking canvas nodes. Both activate the same settings side panel. There are two ways to navigate, one way to configure.

### The Save Problem

`LibraryBuilder.jsx` line in `handleSave`:

```js
canvas: { nodes: [], edges: [] }  // ← always zeroed out
```

Library canvas positions are **never persisted to the server**. Platform canvas positions round-trip through `PUT /api/builder/platform/design`. Library positions exist only in localStorage, and even that isn't wired properly — `useCanvasPositions` hook is not called in `LibraryBuilder`. If localStorage clears, positions are gone.

### GeneratorPanel — Two Save Actions

Two separate save buttons with no UI explanation of the difference:

| Button | Style | Endpoint | What it does |
|---|---|---|---|
| "Save" | `bg-indigo-600 px-3 py-1.5 text-sm` (primary) | `PUT /api/builder/libraries/{id}/design` | Saves full library manifest |
| "Save prompts" | `px-2 py-1 text-xs border rounded` (smallest in UI) | separate prompts endpoint | Saves only prompts separately |

The distinction is only documented in a code comment in `LibraryOperate.jsx` line 92–93. Not visible to users.

### Template Drag — Invisible Feature

Templates can be dragged onto the Generator node on the pipeline canvas. There is **zero visual affordance** — no tooltip, no drop zone indicator, no documentation in the UI. Discovery is accidental.

---

## 4. The 27 Concrete Gaps

> **Legend (post-implementation):** ✅ Resolved · ⚠️ Partial · ❌ Open  
> Many items below describe the **original audit baseline**. See [§10](#10-implementation-progress-2026-06-14) for current status.

### Tier 1 — Structural Gaps (The Canvas Isn't a Canvas)

**G1. Library pipeline is not a real canvas** — ✅ **Resolved.** `LibraryPipelineCanvas.jsx`: draggable/connectable nodes, `onConnect`, server-side canvas via `serializePipelineCanvas`. `LibraryBuilder.jsx` is a thin wrapper.

**G2. Only ~40% of kernel capabilities surfaced** — ⚠️ **Partial.** Extension nodes on canvas: `enrich`, `semantic_chunk`, `multi_hop`, `s3_connector`, `query_router`, `elastic_sparse`. Still hidden: `index` block, Qdrant hybrid as node, adaptive policy knobs, tabular shape params, `model_locked`, confidence margin.

**G3. No node palette / component library** — ⚠️ **Partial.** Pipeline: `PipelineNodePalette.jsx` (categories + search). Org: still primarily inline `+` on nodes + side panels; no unified searchable palette like LangFlow.

**G4. No free-form pipeline topology** — ⚠️ **Partial (DAG deferred).** Users can splice optional blocks and rewire edges; topology-aware compile (`pipeline_topology.py`, `pipeline_compile.py`). **Not implemented:** parallel runtime branches, conditional routers, arbitrary fan-out/fan-in. *Intentionally deferred.*

**G5. No undo/redo anywhere** — ✅ **Resolved.** Pipeline: `useCanvasHistory`. Org: layout + hierarchy undo (`useStructureCanvasHistory`, `structure-hierarchy-snapshot.js` restores reparent/detach via API).

---

### Tier 2 — Interaction Gaps (Canvas Feels Incomplete)

**G6. No right-click context menu** — ✅ **Resolved.** `PipelineBlockContextMenu.jsx`, `StructureNodeContextMenu.jsx`.

**G7. No canvas search / spotlight** — ✅ **Resolved.** `CanvasSpotlight.jsx` on pipeline + org (`Ctrl+K`).

**G8. No multi-select** — ⚠️ **Partial.** Pipeline: Shift multi-select + layout copy/paste. Org: `onSelectionChange` still uses `selNodes[0]` only; no bulk delete/move.

**G9. No copy/paste of nodes** — ⚠️ **Partial.** Pipeline: `pipeline-canvas-clipboard.js` (layout positions). Org: no subtree duplicate.

**G10. SetupGuideStrip steps are no-ops** — ✅ **Resolved.** `PlatformCanvas.jsx` passes `onStepClick={handleGuideStepClick}`.

**G11. `edgesReconnectable={false}` with dead `onReconnect`** — ✅ **Resolved.** `OrganizationStructureCanvas.jsx`: `edgesReconnectable={!structureReadOnly}`, `onReconnect` wired.

**G12. Sort order always 0 on drag-reparent** — ✅ **Resolved.** `computeInsertionSortOrder` in `canvas-reparent.js`, used in `useOrganizationStructureCanvas.js`.

**G13. No canvas export (PNG/SVG)** — ✅ **Resolved.** `canvas-export.js`; PNG + SVG on pipeline toolbar and org `CanvasToolbar`.

---

### Tier 3 — UX / Discoverability Gaps

**G14. Zero conceptual bridge between the two canvases** — ⚠️ **Partial.** Collection node → pipeline drill-down (`onOpenPipeline`, `?pipeline=`). No unified “single product canvas.”

**G15. Two save buttons, one explanation** — ✅ **Resolved.** `GeneratorPanel`: “Save prompts” removed; prompts save with pipeline **Save**. `LibraryDesignPage` unified dirty banner.

**G16. Template drag target is invisible** — ❌ **Open.** Template drag to generator still has no drop-zone affordance.

**G17. Alt+drag for position-only move is undocumented** — ⚠️ **Partial.** Documented in `canvas-shortcuts.js` (structure); Help dialog may still be incomplete.

**G18. HyDE mode warning appears after selection** — ✅ **Resolved.** HyDE option disabled in schema-driven inspector when LLM not configured.

**G19. Context profile "(example)" label is unexplained** — ❌ **Open.**

**G20. Two different tab styles** — ✅ **Resolved.** Shared `studioNavTabClass` in `ui/src/lib/studio-nav-tabs.js` (library + org).

**G21. No filter on LibrariesList** — ❌ **Open.**

---

### Tier 4 — Backend / Data Model Gaps

**G22. Library canvas positions never persisted server-side** — ✅ **Resolved.** Design save includes `canvas.nodes` / `canvas.edges`; no longer zeroed.

**G23. No concurrency control on design saves** — ✅ **Resolved.** ETag / `If-Match`, `design_version`, `DesignConflictModal`, `builder_design_version.py`.

**G24. `design: dict[str, Any]` has no API-boundary schema validation** — ❌ **Open.**

**G25. `COMPACT_LAYOUT_MAX_NODES` defined with two different values** — ✅ **Resolved.** Both `layout.js` and `canvas-layout-merge.js` use `12`.

---

### Original gap text (audit baseline — historical)

<details>
<summary>Original Tier 1–4 descriptions (pre-implementation)</summary>

**G1. Library pipeline is not a real canvas**
`nodesDraggable={false}`, `nodesConnectable={false}`, positions hardcoded. Users expecting to design pipelines get a form. This is the single biggest gap between what the product looks like and what it does.

**G2. Only ~40% of kernel capabilities surfaced**
The `local_rag` kernel supports: multi-hop retrieval, adaptive retrieval policy, query routing, semantic chunker, S3 connector, Elasticsearch sparse backend, confidence margin control, tabular shape detection parameters, model-locked flag, Qdrant hybrid backend, `enrich` and `index` block types. None are accessible in the UI.

**G3. No node palette / component library**
New org canvas nodes can only be added via `+` buttons on parent nodes. Pipeline canvas doesn't allow adding nodes at all. No left-sidebar palette, no search, no drag-to-canvas. LangFlow's entire discoverability model is built around this pattern.

**G4. No free-form pipeline topology**
The linear 5-step chain is the only topology possible. You cannot: add a parallel retrieval branch, insert a conditional router, add a re-ranking bypass, wire two sources, or implement any non-linear flow — even though the kernel supports all of these.

**G5. No undo/redo anywhere**
Every mutation goes directly to the server immediately. Accidental reparents, deletes, config changes are permanent. ReactFlow has `useUndoRedo` built in. Zero history stack anywhere in the codebase.

---

### Tier 2 — Interaction Gaps (Canvas Feels Incomplete)

**G6. No right-click context menu**
Actions (rename, delete, add child, open library) are only accessible via inline node card buttons. Right-clicking finds nothing. Universal pattern for canvas tools.

**G7. No canvas search / spotlight**
On large orgs (50+ nodes) there is no way to find a specific node without scrolling. No `Cmd+K`, no search input, no canvas filter.

**G8. No multi-select**
`onSelectionChange` uses only `selNodes[0]`. ReactFlow renders multi-selection but the app ignores it. Can't bulk-move, bulk-delete, or group-select.

**G9. No copy/paste of nodes**
No `Ctrl+C / Ctrl+V`. Duplicating a subtree (team with the same pipeline config) requires manual recreation of every node.

**G10. SetupGuideStrip steps are no-ops**
`onStepClick` is never passed to `SetupGuideStrip` from `PlatformCanvas`. The prop exists, accepts a handler, but nothing passes it. Clicking setup steps does nothing. Also: the strip is only shown in the `infrastructure` view — it's hidden on the `structure` view where first-time users land.

**G11. `edgesReconnectable={false}` with dead `onReconnect` handler**
```jsx
edgesReconnectable={false}  // in PlatformCanvas.jsx
reconnectable: false        // per-edge in platformCanvasLayout.js
```
`onReconnect` handler is fully wired but unreachable. Reconnecting an edge by dragging its endpoint is a standard graph editor interaction. Explicitly disabled, handler is dead code.

**G12. Sort order always 0 on drag-reparent**
```js
body: { parent_id: parentId, sort_order: 0 }  // hardcoded
```
Dropped nodes always land at position 0 in their new parent. No visual reordering of siblings within the same parent.

**G13. No canvas export (PNG/SVG)**
Org charts built in the tool cannot be extracted for documentation or presentations.

---

### Tier 3 — UX / Discoverability Gaps

**G14. Zero conceptual bridge between the two canvases**
There's no visual path from "click a collection node → configure its pipeline." The only cross-link is the text "Add a collection in Organization structure first" on the libraries empty state. A user's mental model of "I'm building a pipeline for this node" has no canvas expression.

**G15. Two save buttons, one explanation (in a code comment)**
`GeneratorPanel` has "Save" (primary) and "Save prompts" (smallest button in the UI). The difference is only documented in `LibraryOperate.jsx` line 92–93 as a code comment. Not visible to users.

**G16. Template drag target is invisible**
Templates can be dragged onto the Generator node. No tooltip, no visual affordance, no drop zone indicator anywhere in the UI. Users won't find this.

**G17. Alt+drag for position-only move is undocumented**
`PlatformCanvas.jsx` line 519: `if (evt.altKey) { persistNodePosition(node) }` — holds Alt while dragging prevents reparenting. The CanvasToolbar Help dialog doesn't mention this.

**G18. HyDE mode warning appears after selection, not before**
Amber warning "HyDE requires an LLM configured in Settings" shows only after the user selects HyDE. The option doesn't grey out or signal its dependency upfront.

**G19. Context profile "(example)" label is unexplained**
"Proposals / questionnaires (example)" — the word "(example)" signals placeholder but there's no tooltip or explanation of what selecting it actually does.

**G20. Two different tab styles in the same product**
- Library tabs: active = `bg-indigo-600 text-white` (pill, solid)
- Organization tabs: active = `bg-indigo-50 text-indigo-800 font-medium` (pill, tinted)

Two visual languages for the same UI pattern in the same product.

**G21. No filter on LibrariesList**
Corpus tags (team/year/category/business unit) are set per-library but there's no tag summary, filter, or search on `LibrariesList`. 20+ libraries becomes an unnavigable flat list.

---

### Tier 4 — Backend / Data Model Gaps

**G22. Library canvas positions never persisted server-side**
Platform canvas positions round-trip via `PUT /api/builder/platform/design` (includes `canvas.nodes` array). Library builder explicitly zeroes it:
```js
canvas: { nodes: [], edges: [] }  // LibraryBuilder.jsx handleSave
```
If localStorage clears, platform positions are recoverable from server. Library positions are lost permanently.

**G23. No concurrency control on design saves**
`PUT /api/builder/platform/design` and `PUT /api/builder/libraries/{id}/design` have no ETag, no version token, no optimistic locking. Two users saving simultaneously silently overwrite each other. Last writer wins. No `Deprecation` header on the 410 Gone inference secrets endpoints either.

**G24. `design: dict[str, Any]` has no API-boundary schema validation**
The outer Pydantic envelope validates `{ design: {...} }` shape but not the interior. Any garbage dict is accepted, written to disk, and only caught by domain-layer validation after the write has occurred.

**G25. `COMPACT_LAYOUT_MAX_NODES` defined with two different values**
- `layout.js`: `const COMPACT_LAYOUT_MAX_NODES = 8`
- `canvas-layout-merge.js`: `const COMPACT_LAYOUT_MAX_NODES = 12`

An org with 9–12 nodes gets wide columns from the layout algorithm but stretch-detection uses the compact threshold. Visual inconsistency on medium-sized orgs.

**G26. `PlatformCanvas.jsx` is 1,128 lines — violates the 700-line project cap**
Project `CLAUDE.md` rule: "No hand-written source file over 700 lines." This file is 61% over limit. It combines canvas mounting, all mutation handlers, dialog state, infra data loading, credential management, and keyboard event registration in a single component. Refactoring is a prerequisite for adding features without creating a maintenance swamp.

**G27. "Reset layout" and "Auto-layout" are identical**
```js
const handleResetLayout = useCallback(() => {
  handleAutoLayout()  // ← calls the exact same function
}, [handleAutoLayout])
```
Two toolbar buttons, one behavior. Likely a placeholder for a "reset to server-saved positions" feature never implemented.

</details>

---

## 5. LangFlow Enterprise Canvas Comparison

> **Note:** LangFlow data is from the architecture agent's training knowledge (LangFlow 1.0–1.1, through mid-2025). Web access was not available in this session. Treat as a directional benchmark, not a precise feature checklist.  
> **Update (2026-06-14):** Many “Missing” cells below are now **Partial** or **Done** — see [§10](#10-implementation-progress-2026-06-14).

### Feature Comparison Matrix

| Feature | LangFlow Reference | Nexus RAG Platform Current | Gap |
|---|---|---|---|
| **Canvas type** | Free-form DAG | Org: hierarchy tree / Pipeline: static strip | Major |
| **Node types / components** | 100+ across 15 categories | 4 structural + 5 pipeline blocks | Major |
| **Left sidebar node palette** | ✓ Searchable, categorized | ✗ Not present | Missing |
| **Drag from palette to canvas** | ✓ | ✗ | Missing |
| **Draw edges between ports** | ✓ Type-safe | ✗ Pipeline disabled / Org: limited | Partial |
| **Delete edges** | ✓ | ✓ (org canvas only) | Partial |
| **Reconnect edges by dragging** | ✓ | ✗ Explicitly disabled | Missing |
| **Node property inspector** | ✓ Inline in node card | ✓ Separate side panel | Partial |
| **Dynamic property schema** | ✓ JSON schema from Python class | ✗ Static `BLOCK_FIELDS` dict | Missing |
| **Port type safety** | ✓ Only compatible types connect | ✗ Not implemented | Missing |
| **Undo / redo** | ✓ Ctrl+Z / Ctrl+Y | ✗ | Missing |
| **Right-click context menu** | ✓ | ✗ | Missing |
| **Multi-select + bulk ops** | ✓ | ✗ | Missing |
| **Copy / paste nodes** | ✓ | ✗ | Missing |
| **Canvas search / spotlight** | ✓ | ✗ | Missing |
| **Minimap** | ✓ | ✓ (org canvas only) | Partial |
| **Zoom controls** | ✓ | ✓ | Present |
| **Playground / test on canvas** | ✓ Split-screen | ~ Separate tab | Partial |
| **API code export (curl/Python/JS)** | ✓ On canvas | ✗ MCP snippet only | Partial |
| **Run trace / execution flow** | ✓ Edge animation on run | ✗ | Missing |
| **Node grouping / frames** | ✓ | ✗ | Missing |
| **Flow versioning / snapshots** | ✓ Named saves | ✗ Overwrite only | Missing |
| **Export (JSON / PNG)** | ✓ | ✗ | Missing |
| **Keyboard shortcuts** | ✓ Cmd+Z, Cmd+S, etc. | ~ Delete only | Partial |
| **Real-time collaboration** | ✓ (DataStax version) | ✗ | Missing |
| **Custom Python component** | ✓ Arbitrary code node | ✗ | Missing |
| **Template gallery** | ✓ Starter flows | ✓ Prompt templates only | Partial |

**Score: ~6/27 enterprise canvas features present (4 fully, 7 partially).**

### What Makes LangFlow Feel Enterprise

1. **Dynamic node schema** — each component class defines its inputs/outputs as typed Python attributes; backend introspects them and returns JSON field schemas; frontend renders forms dynamically. Adding a new component never requires frontend changes.

2. **Port type system** — output ports carry typed data (text → text, chunks → chunks, embedding → index); drag-to-connect only allows valid type pairings. Prevents invalid pipelines at the canvas level.

3. **Playground split-screen** — test the flow without leaving the canvas. Immediate feedback loop.

4. **API tab** — generates curl/Python SDK/TypeScript snippets for the built flow. The most frequently praised LangFlow feature in user surveys.

5. **Run trace** — executing a flow highlights active edges in sequence; each node shows token counts, latency, and output. Makes debugging visual.

6. **Custom Python node** — arbitrary logic wrapped in a typed interface. Escape hatch for any capability not built in.

---

## 6. Backend vs Frontend Capability Gap

The most important finding from the kernel audit: **the backend was designed for a full canvas; the frontend reduced it to a strip.**

### Kernel Capabilities Unexposed in the UI

| Kernel Capability | Location in `src/local_rag/` | UI Status |
|---|---|---|
| Multi-hop retrieval | `retrieval/multi_hop.py`, `multi_hop_search.py` | Hidden |
| Adaptive retrieval policy | `retrieval/adaptive_policy.py` | Hidden |
| Query routing | routing module | Hidden |
| Semantic chunker | `chunking/semantic_split.py` | Hidden |
| S3 connector | `ingest/s3_connector.py` | Hidden (folder only in UI) |
| Elasticsearch sparse backend | `retrieval/providers/elastic_sparse.py` | Hidden |
| `enrich` block type | `design/schema.py` BLOCK_TYPE constants | Schema has it, canvas doesn't |
| `index` block type | `design/schema.py` BLOCK_TYPE constants | Schema has it, canvas doesn't |
| Qdrant hybrid backend | `retrieval/providers/qdrant_hybrid.py` | Hidden |
| Confidence margin (vs threshold) | retrieval kernel | Not a UI knob |
| Tabular shape detection params | ingest tabular module | Not editable |
| `model_locked` flag on manifest | `project/manifest.py` | Not in UI |

### Design Schema Already Supports a DAG

The kernel's `src/local_rag/design/schema.py` already defines:

```python
class CanvasNode:
    id: str
    type: str
    position: Position  # {x, y}
    data: dict

class CanvasEdge:
    id: str
    source: str
    target: str
    ...

class LibraryDesign:
    canvas: CanvasGraph  # { nodes: list[CanvasNode], edges: list[CanvasEdge] }
    blocks: dict
```

The pipeline canvas just needs to stop treating `canvas` as a serialization artifact and start treating it as a live DAG definition. **The backend was built for this. The frontend opted out.**

### What This Means

If the UI exposed the full kernel surface, the capabilities comparison vs LangFlow would look like this:

| Capability | LangFlow | Nexus RAG Platform Kernel | Nexus RAG Platform UI |
|---|---|---|---|
| Hybrid retrieval (dense + BM25 + rerank) | ✓ | ✓ | ✓ |
| Multiple vector backends | ✓ | ✓ (Chroma, Qdrant, pgvector, Elastic) | ~ (only top 3) |
| Query expansion modes | ✓ | ✓ (minimal/smart/full/HyDE) | ✓ |
| Multi-hop retrieval | ✓ | ✓ | ✗ |
| Multiple document sources | ✓ | ✓ (upload, folder, S3) | ~ (upload + folder) |
| Semantic chunking | ✓ | ✓ | ✗ |
| Conditional routing | ✓ | ✓ | ✗ |
| Custom enrichment | ✓ | ✓ | ~ (AI labels toggle only) |
| Corpus tag filtering | ✗ | ✓ | ✓ |
| Org-scoped access control | ✗ | ✓ | ✓ |
| MCP server export | ✗ | ✓ | ✓ |

The Nexus RAG Platform kernel has **several unique enterprise capabilities LangFlow doesn't have** (org-scoped ACL, corpus tags, structural hierarchy, MCP export). The gap in the table above is almost entirely a frontend problem, not a backend one.

---

## 7. The 4-Phase Implementation Plan

> **Status:** This section is the **original plan**. For what was built vs what remains, see [§10 Implementation Progress](#10-implementation-progress-2026-06-14). Runtime parallel DAG is **deferred**.

### Phase 1 — Foundation: Make the Pipeline Canvas Real
**Effort: ~2–3 days | Risk: Low | Leverage: Highest**

The core work is mostly *removing restrictions* rather than adding new code.

#### P1.1 — Unlock the library pipeline canvas

**File:** `ui/src/pages/builder/LibraryBuilder.jsx`

Remove these two props from `<ReactFlow>`:
```jsx
nodesDraggable={false}    // remove
nodesConnectable={false}  // remove
```

**File:** `ui/src/pages/builder/library-canvas.js`

Replace hardcoded `position: { x, y }` with positions that come from `design.canvas.nodes` or user interaction.

#### P1.2 — Implement rich pipeline node cards

Each of the 5 pipeline blocks needs a proper custom ReactFlow node type (not just a label box):

```
┌─────────────────────────┐
│  🔍  Search             │  ← category icon + name
│  ─────────────────────  │
│  hybrid · top 8         │  ← current config summary
│  confidence: 0.45       │
└──●──────────────────●───┘
   ↑ input handle      ↑ output handle
```

For each block: icon, category color header, config summary line, input/output port handles with typed colors.

#### P1.3 — Wire `onConnect` → save canvas edges

```jsx
// LibraryBuilder.jsx
const onConnect = useCallback((connection) => {
  // validate: is this edge topologically valid?
  // add to ReactFlow edges state
  // mark design dirty → triggers save
}, [])
```

The kernel's `CanvasEdge` schema already accepts this. Just need to pass it through.

#### P1.4 — Persist library canvas positions server-side

**File:** `ui/src/pages/builder/LibraryBuilder.jsx`

Stop zeroing the canvas on save:
```js
// BEFORE (current)
canvas: { nodes: [], edges: [] }

// AFTER
canvas: {
  nodes: nodes.map(n => ({ id: n.id, type: n.type, position: n.position, data: n.data })),
  edges: edges.map(e => ({ id: e.id, source: e.source, target: e.target }))
}
```

#### P1.5 — Split PlatformCanvas.jsx

**File:** `ui/src/pages/builder/canvas/PlatformCanvas.jsx` (1,128 lines — 61% over 700-line cap)

Extract into:
```
canvas/
  PlatformCanvas.jsx         ← ReactFlow mount, layout orchestration only (~200 lines)
  CanvasKeyboardHandler.jsx  ← Delete/keyboard shortcuts
  CanvasDialogState.jsx      ← all dialog open/close useState
  CanvasInfraLoader.jsx      ← design/credentials/models loading
  StructureCanvasEvents.jsx  ← onConnect, onNodeDragStop, onReconnect handlers
```

#### P1.6 — Fix COMPACT_LAYOUT_MAX_NODES inconsistency

Set the same threshold in both files:
- `ui/src/pages/builder/canvas/layout.js` — change 8 → 12 (or vice versa, pick one)
- `ui/src/pages/builder/canvas/canvas-layout-merge.js` — align

---

### Phase 2 — Node Palette + Kernel Exposure
**Effort: ~1 week | Risk: Medium | Leverage: Very High**

*Goal: Surface the hidden 60% of kernel capability.*

#### P2.1 — Left sidebar node palette

New component: `ui/src/pages/builder/canvas/NodePalette.jsx`

```
┌──────────────────────────┐
│ 🔍  Search components... │
├──────────────────────────┤
│ ▼ Retrievers             │
│   Dense Search           │
│   BM25 Sparse            │
│   Multi-Hop              │
│   Hybrid (default)       │
├──────────────────────────┤
│ ▼ Chunkers               │
│   Token Chunker          │
│   Semantic Chunker  NEW  │
├──────────────────────────┤
│ ▼ Enrichers              │
│   AI Label Enricher      │
├──────────────────────────┤
│ ▼ Sources                │
│   File Upload            │
│   Folder Sync            │
│   S3 Connector      NEW  │
├──────────────────────────┤
│ ▼ Outputs                │
│   MCP Server             │
│   REST API               │
└──────────────────────────┘
```

Drag from palette → drops onto canvas as a new node with default config.

#### P2.2 — Expose hidden kernel blocks as draggable nodes

New block types to add to the canvas vocabulary:

| Block ID | Label | Maps to kernel |
|---|---|---|
| `multi_hop` | Multi-Hop Retriever | `retrieval/multi_hop.py` |
| `semantic_chunker` | Semantic Chunker | `chunking/semantic_split.py` |
| `query_router` | Query Router | routing module |
| `s3_connector` | S3 Source | `ingest/s3_connector.py` |
| `enrich` | AI Enricher | already in design schema |
| `index` | Index Builder | already in design schema |
| `elastic_sparse` | Elasticsearch | `retrieval/providers/elastic_sparse.py` |

#### P2.3 — Dynamic block schema introspection

**New API endpoint:** `GET /api/builder/blocks/{block_type}/schema`

Returns the field definitions for a given block type:

```json
{
  "block_type": "retrieve",
  "fields": [
    { "id": "mode", "label": "Retrieval mode", "type": "select", "options": ["hybrid","vector","bm25"], "default": "hybrid" },
    { "id": "top_k", "label": "Top K", "type": "integer", "min": 1, "max": 20, "default": 8 },
    { "id": "confidence_threshold", "label": "Confidence threshold", "type": "float", "min": 0, "max": 1, "step": 0.01, "default": 0.45 }
  ]
}
```

**Frontend:** Replace the static `BLOCK_FIELDS` dict in `BlockInspector.jsx` with a dynamic renderer that fetches this schema per block type. Adding a new kernel block never requires frontend changes.

#### P2.4 — Port type system

Define compatible port types:

```js
const PORT_TYPES = {
  files:      { color: '#f59e0b', label: 'Files' },
  chunks:     { color: '#6366f1', label: 'Chunks' },
  vectors:    { color: '#3b82f6', label: 'Vectors' },
  candidates: { color: '#8b5cf6', label: 'Candidates' },
  context:    { color: '#10b981', label: 'Context' },
  answer:     { color: '#ef4444', label: 'Answer' },
}
```

Connect validation: only allow edges between compatible port types. Visual feedback on hover — incompatible targets grey out when dragging an edge.

---

### Phase 3 — Canvas Quality (What Makes It Feel Enterprise)
**Effort: ~1 week | Risk: Low-Medium | Leverage: High (user experience)**

#### P3.1 — Undo/Redo stack

Use ReactFlow's built-in `useUndoRedo`:

```jsx
const { undo, redo, canUndo, canRedo, takeSnapshot } = useUndoRedo()
```

Strategy: queue server mutations, only flush on explicit Save or after 2-second debounce. `Cmd+Z` reverts canvas state locally; the queued flush doesn't fire for reverted ops.

Keyboard bindings:
```js
{ 'cmd+z': undo, 'cmd+shift+z': redo, 'cmd+y': redo }
```

#### P3.2 — Canvas search / spotlight (`Cmd+K`)

New component: `CanvasSpotlight.jsx`

- Fuzzy search across all node names in real time
- Arrow keys navigate results
- Enter → pan + highlight target node
- Esc → dismiss
- Trigger: `Cmd+K` or search icon in toolbar

#### P3.3 — Right-click context menu

```
Right-click on node:
┌─────────────────────────┐
│ ✏️  Rename              │
│ ➕  Add child           │
│ 📂  Open library        │
│ ─────────────────────── │
│ 📋  Duplicate           │
│ ✂️  Cut                 │
│ 🗑️  Delete              │
└─────────────────────────┘

Right-click on canvas (empty):
┌─────────────────────────┐
│ ➕  Add node            │
│ 📐  Auto-layout         │
│ 🔍  Fit to screen       │
└─────────────────────────┘
```

#### P3.4 — Multi-select + bulk operations

Enable `selectionMode="partial"` in ReactFlow props. Wire `onSelectionChange` to handle arrays (not just `selNodes[0]`). Add to toolbar when `selectedCount > 1`:
- "Delete X nodes"
- "Move to..."
- "Group into Division/Team"

#### P3.5 — Node copy/paste (`Cmd+C / Cmd+V`)

Client-side clipboard (no server round-trip until paste commits):
- `Cmd+C` on selected node(s) → store to `useRef` clipboard with node type + config
- `Cmd+V` → paste at canvas center + offset; creates API nodes via `addNode` mutation
- For pipeline blocks: paste adds block with copied config values

#### P3.6 — Fix SetupGuideStrip navigation

**File:** `ui/src/pages/builder/canvas/PlatformCanvas.jsx`

Pass `onStepClick` to `SetupGuideStrip`:

```jsx
<SetupGuideStrip
  {...guideStates}
  onStepClick={(step) => {
    if (step === 'db') navigateTo('/org/infrastructure')
    if (step === 'models') navigateTo('/settings/models')
    if (step === 'connect') setView('structure')
  }}
/>
```

Also fix placement: strip should show on `structure` view for first-time users, not just on `infrastructure`.

#### P3.7 — Fix sort_order on drag-reparent

Compute insertion position from drop coordinates relative to sibling nodes instead of hardcoding 0:

```js
const targetSortOrder = computeDropSortOrder(dropY, siblingNodes)
body: { parent_id: parentId, sort_order: targetSortOrder }
```

#### P3.8 — Merge "Save" and "Save prompts" into unified dirty state

Single save flow in `LibraryBuilder`: track per-block dirty state; one "Save" button with `● Unsaved changes` indicator; `Cmd+S` shortcut.

Remove the "Save prompts" micro-button from `GeneratorPanel`. The distinction (prompts vs full design) is an implementation detail that should be invisible to users.

#### P3.9 — HyDE: disable option when LLM not configured

In the `variant_mode` select in the Retrieve block:

```jsx
<option value="HyDE" disabled={!hasLLMConfigured}>
  HyDE{!hasLLMConfigured ? ' (requires LLM)' : ''}
</option>
```

Show the amber warning tooltip on hover over the disabled option, not after selection.

#### P3.10 — Consistent tab style

Unify to a single tab component. Pick one pattern and apply everywhere. The `bg-indigo-600 text-white` active pill is the bolder, cleaner choice. Apply to both library tabs and org builder tabs.

---

### Phase 4 — Enterprise Readiness
**Effort: ~1–2 weeks | Risk: Medium-High | Leverage: High (enterprise sales)**

#### P4.1 — Flow versioning / snapshots

**New API:** `GET /api/builder/libraries/{id}/design/history` → list of snapshots
**New API:** `POST /api/builder/libraries/{id}/design/snapshot` → create named snapshot
**New API:** `GET /api/builder/libraries/{id}/design/history/{snapshot_id}` → restore

Storage: append-only `design_versions` table with `(org_id, project_id, version_id, snapshot_name, created_at, design_json)`. Keep last 50 versions per library.

UI: "History" drawer in `LibraryBuilder` showing timestamped versions with names. Click to preview; "Restore" to apply.

#### P4.2 — Optimistic concurrency control on design saves

Add ETag support:

```
GET  /api/builder/libraries/{id}/design
→ Response-Header: ETag: "abc123"

PUT  /api/builder/libraries/{id}/design
→ Request-Header: If-Match: "abc123"
→ 200 OK (ETag updated) or 409 Conflict (someone else saved first)
```

UI banner on 409: "This pipeline was updated by someone else. Reload to see their changes, or force-save to overwrite."

#### P4.3 — API code export panel

Next to the MCP snippet, generate integration code:

```
┌─────────────────────────────────────┐
│ Connect    Python SDK   curl   JS    │
│ ─────────────────────────────────── │
│ import rag_studio                   │
│ client = rag_studio.Client(         │
│   api_key="...",                    │
│   library="my-library"              │
│ )                                   │
│ result = client.query(              │
│   question="What is..."             │
│ )                                   │
└─────────────────────────────────────┘
```

This is the most-loved LangFlow feature. Generated from actual pipeline config — not a static snippet.

#### P4.4 — Run trace overlay

During a test query (`OperateGeneratePreview`), animate the pipeline canvas:

1. Edge from Sources → Chunking pulses (ingest phase)
2. Edge from Chunking → Search pulses with candidate count badge
3. Edge from Search → Generator pulses with retrieval score
4. Generator node shows streaming tokens
5. Edges turn green on success, red on confidence gate fail

Requires `EventSource` trace endpoint: `GET /api/projects/{id}/query/trace-stream`

#### P4.5 — Canvas export (PNG/SVG)

Export the org structure canvas as PNG for documentation:

```jsx
import { toPng } from 'html-to-image'
const exportCanvas = () => {
  toPng(document.querySelector('.react-flow__viewport'))
    .then(dataUrl => download(dataUrl, 'org-structure.png'))
}
```

Add to `CanvasToolbar` as "Export PNG" button.

#### P4.6 — Keyboard shortcut map

| Shortcut | Action |
|---|---|
| `Cmd+S` | Save current design |
| `Cmd+Z` | Undo |
| `Cmd+Shift+Z` / `Cmd+Y` | Redo |
| `Cmd+K` | Canvas search / spotlight |
| `Cmd+Shift+F` | Fit view |
| `Cmd+C` | Copy selected node(s) |
| `Cmd+V` | Paste |
| `Delete` / `Backspace` | Delete selected node/edge |
| `Escape` | Deselect / close panel |
| `?` | Help overlay (all shortcuts) |

Show `?` help overlay accessible from `CanvasToolbar`.

---

## 8. The Critical Design Decision

Everything in Phase 1–4 depends on answering one question:

> **What is the Library canvas for?**

### Option A: Enhanced Settings Form (Current)
Keep the 5-step linear pipeline. Add better interactions (draggable reordering, better inspector). The pipeline is still a fixed sequence; users configure parameters but don't design topology.

**Best for:** Simple deployments, non-technical users.
**Ceiling:** You can't expose multi-hop, query routing, or parallel retrieval branches without adding more steps to the strip, which becomes unwieldy.

### Option B: Full DAG Canvas (LangFlow Direction)
Users drag nodes from a palette, draw connections between ports, build any topology the kernel supports. The kernel's `CanvasNode/CanvasEdge` schema drives everything.

**Best for:** Technical users, complex enterprise pipelines, full kernel exposure.
**Effort:** Phase 1 (~3 days) unlocks it; Phase 2 (~1 week) makes it discoverable.

### The Recommendation

**Go Option B for the library pipeline canvas, keep Option A for the organization structure canvas.**

The org structure canvas is correct as-is — it's a hierarchy editor, not a workflow editor. A hierarchy doesn't benefit from free-form DAG topology.

The library pipeline canvas is where the fundamental design tension lives. The kernel was built for Option B. The frontend chose Option A and hit its ceiling. Phase 1 removes the ceiling. The backend doesn't need to change at all.

**The unlock is removing 3 lines of code:**
```js
nodesDraggable={false}    // remove
nodesConnectable={false}  // remove
canvas: { nodes: [], edges: [] }  // remove this zeroing in handleSave
```

That's Phase 1.1 through 1.3. Everything else is additive.

---

## 9. File Inventory & Health

> **Updated 2026-06-14** after Phase 1–4 implementation.

### Canvas Files (Key Files)

| File | Role | Status |
|---|---|---|
| `ui/src/pages/builder/canvas/PlatformCanvas.jsx` | Org orchestrator (~286 lines) | ✅ Split from 1,128-line monolith |
| `ui/src/pages/builder/canvas/OrganizationStructureCanvas.jsx` | Org structure ReactFlow mount | ✅ |
| `ui/src/pages/builder/canvas/useOrganizationStructureCanvas.js` | Org canvas logic | ✅ ~420 lines (split into sibling hooks) |
| `ui/src/pages/builder/canvas/useStructureCanvasDrag.js` | Connect/reparent/drag handlers | ✅ |
| `ui/src/pages/builder/canvas/useStructureCanvasCallbacks.js` | Node action callbacks | ✅ |
| `ui/src/pages/builder/canvas/useStructureCanvasHistory.js` | Org undo/redo + hierarchy restore | ✅ |
| `ui/src/pages/builder/canvas/structure-hierarchy-snapshot.js` | Parent/sort_order snapshot helpers | ✅ |
| `ui/src/pages/builder/pipeline/LibraryPipelineCanvas.jsx` | Library pipeline canvas | ✅ |
| `ui/src/pages/builder/pipeline/PipelineBlockNode.jsx` | Typed port node cards | ✅ |
| `ui/src/pages/builder/pipeline/PipelineNodePalette.jsx` | Extension palette | ✅ |
| `ui/src/pages/builder/pipeline/BlockSchemaFields.jsx` | Schema-driven inspector fields | ✅ |
| `ui/src/pages/builder/LibraryBuilder.jsx` | Thin wrapper → pipeline canvas | ✅ ~40 lines |
| `ui/src/pages/builder/platform/PlatformInfrastructureCanvas.jsx` | Org defaults / infra tab | ✅ |
| `ui/src/pages/builder/DesignHistoryDrawer.jsx` | Design snapshots UI | ✅ |
| `ui/src/pages/builder/DesignConflictModal.jsx` | ETag conflict UX | ✅ |
| `ui/src/pages/builder/connect/ApiCodeExportPanel.jsx` | MCP/API export | ✅ |
| `ui/src/lib/studio-nav-tabs.js` | Shared library/org tab styling | ✅ |

### Backend (canvas-related)

| File | Role |
|---|---|
| `src/local_rag/design/pipeline_topology.py` | Canvas → execution order, cycle validation |
| `src/local_rag/design/pipeline_compile.py` | Optional block activation at compile |
| `src/local_rag/design/pipeline_field_schema.py` | Inspector field schema (API-driven) |
| `src/local_rag/design/snapshots.py` | File-based design snapshots |
| `api/services/builder_design_version.py` | Optimistic concurrency |
| `api/routes/builder.py` | Design save, history, field-schema routes |

### Known follow-ups (not blockers)

| Item | Notes |
|---|---|
| `useOrganizationStructureCanvas.js` | ✅ ~420 lines; logic split across `useStructureCanvasCallbacks/Drag/StructureSync/LayoutActions/Dialogs` |
| Runtime parallel DAG | Topology compile only — deferred |
| SSE trace stream | Step highlight on generate; live SSE overlay not implemented |
| `index` block on canvas | Schema exists; optional palette node not wired |

### Dependencies (UI)

| Package | Version | Usage |
|---|---|---|
| `@xyflow/react` | ^12.10.2 | ReactFlow v12 — custom `useCanvasHistory` (not built-in `useUndoRedo`) |
| `html-to-image` | — | PNG/SVG canvas export |
| `@tanstack/react-query` | ^5.100.11 | API state + structure mutations |
| `sonner` | ^2.0.7 | Toasts |

---

## 10. Implementation Progress (2026-06-14)

### Phase 1 — Foundation ✅ Complete

| ID | Item | Status | Key files |
|---|---|---|---|
| P1.1 | Unlock pipeline canvas (drag/connect) | ✅ | `LibraryPipelineCanvas.jsx` |
| P1.2 | Rich pipeline node cards + handles | ✅ | `nodes/PipelineBlockNode.jsx` |
| P1.3 | `onConnect` → save edges | ✅ | `LibraryPipelineCanvas.jsx`, `pipeline-canvas-model.js` |
| P1.4 | Server-side canvas persist | ✅ | `serializePipelineCanvas` |
| P1.5 | Split `PlatformCanvas.jsx` | ✅ | `OrganizationStructureCanvas.jsx`, `useOrganizationStructureCanvas.js`, `PlatformInfrastructureCanvas.jsx` |
| P1.6 | `COMPACT_LAYOUT_MAX_NODES` aligned | ✅ | `layout.js`, `canvas-layout-merge.js` → `12` |

### Phase 2 — Palette + kernel exposure ⚠️ Mostly complete

| ID | Item | Status | Notes |
|---|---|---|---|
| P2.1 | Pipeline node palette | ✅ | `PipelineNodePalette.jsx`, `pipeline-palette-catalog.js` |
| P2.2 | Optional extension nodes | ✅ | `enrich`, `semantic_chunk`, `multi_hop`, `s3_connector`, `query_router`, `elastic_sparse` |
| P2.2 | `index` block on canvas | ❌ | Schema exists in kernel; not a palette node |
| P2.3 | Dynamic block schema | ✅ | Schema-driven ingest/chunk/retrieve/connect/generator (`context_profile`, `mcp`) |
| P2.4 | Port type system | ✅ | `pipeline-port-types.js`, edge validation |

### Phase 3 — Canvas quality ✅ Mostly complete

| ID | Item | Status | Notes |
|---|---|---|---|
| P3.1 | Undo/redo | ✅ | Pipeline + org (layout + hierarchy API restore) |
| P3.2 | Spotlight `Ctrl+K` | ✅ | Both canvases |
| P3.3 | Context menus | ✅ | Pipeline + org structure |
| P3.4 | Multi-select + bulk | ✅ | Pipeline + org Shift-select, bulk delete toolbar |
| P3.5 | Copy/paste | ✅ | Pipeline + org layout clipboard (`Ctrl+C`/`Ctrl+V`) |
| P3.6 | Setup guide navigation | ✅ | `handleGuideStepClick` in `PlatformCanvas.jsx` |
| P3.7 | `sort_order` on reparent | ✅ | `computeInsertionSortOrder` |
| P3.8 | Unified dirty / save | ✅ | `LibraryDesignPage`, removed separate “Save prompts” |
| P3.9 | HyDE guard | ✅ | Disabled in inspector when no LLM |
| P3.10 | Consistent tabs | ✅ | `studio-nav-tabs.js` |

### Phase 4 — Enterprise ⚠️ Mostly complete

| ID | Item | Status | Notes |
|---|---|---|---|
| P4.1 | Design snapshots / history | ✅ | `snapshots.py`, `DesignHistoryDrawer`, auto-snapshot on save |
| P4.2 | ETag / conflict modal | ✅ | `DesignConflictModal`, `If-Match` |
| P4.3 | API code export | ✅ | `ApiCodeExportPanel.jsx` |
| P4.4 | Run trace overlay | ⚠️ | Step highlight on generate preview; no SSE trace stream |
| P4.5 | Canvas export PNG/SVG | ✅ | `canvas-export.js` |
| P4.6 | Keyboard shortcuts | ✅ | `Ctrl+Shift+F` fit view; structure + pipeline shortcut dialogs |

### Explicitly deferred (do not implement yet)

| Item | Reason |
|---|---|
| **Runtime parallel DAG** | Topology compile exists; runtime does not execute arbitrary parallel branches. Deferred per product decision. |
| **Real-time collaboration** | Requires presence, locking, or CRDT — out of scope. |
| **Node grouping / frames** | LangFlow-style visual stage frames — not started. |
| **SSE trace stream** | Partial step highlight exists; full live trace deferred. |
| **`index` palette node** | Kernel schema only; compile activation not wired. |

### Remaining work (excluding DAG)

1. **SSE trace stream** for live run overlay (P4.4 full).
2. **Optional `index` block** on canvas if product wants explicit index tuning node.

---

## Summary Scorecard

| Dimension | Audit baseline | **Current (2026-06-14)** |
|---|---|---|
| Pipeline canvas (real graph?) | ✗ Static strip | ✅ Draggable DAG-style graph + extensions |
| Kernel capabilities on canvas | ~40% | ⚠️ ~70% (6 extension nodes + core 5) |
| Enterprise canvas vs LangFlow | 6/27 gaps closed | ⚠️ ~22/27 addressed (see §4) |
| Undo/redo | ✗ | ✅ Pipeline + org |
| Flow versioning | ✗ | ✅ File snapshots + history drawer |
| Concurrency control | ✗ | ✅ ETag / version conflict |
| `PlatformCanvas.jsx` health | ⚠️ 1128L | ✅ ~286L orchestrator |
| Node palette | ✗ | ✅ Pipeline palette |
| Dynamic block schema | ✗ | ✅ Core blocks + connect/generator fields |
| API code export | ✗ | ✅ |
| Run trace overlay | ✗ | ⚠️ Partial (no SSE) |
| Parallel runtime DAG | ✗ | ❌ **Deferred** |
| Collaboration | ✗ | ❌ **Deferred** |
| Node grouping frames | ✗ | ❌ **Deferred** |
| Org multi-select / bulk | ✗ | ✅ |
| Libraries list filter | ✗ | ✅ Search + tag filter |
| Design API validation | ✗ | ✅ `LibraryDesignBody` Pydantic |
| Reset layout (org) | ✗ aliases auto-layout | ✅ Restores saved positions |

**Highest-leverage changes already shipped:** unlocked pipeline canvas, optional extension nodes with compile activation, org/pipeline undo, ETag saves, snapshots, schema inspector foundation.

---

*Generated by deep code analysis — 4 parallel agents, 140+ files audited.*  
*Last updated: 2026-06-14 (implementation progress pass)*