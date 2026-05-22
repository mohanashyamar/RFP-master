# SmartD — Low-Code Canvas Editor Specification

> **Document purpose:** Full design and interaction specification for the SmartD visual canvas editor.  
> **Audience:** Any developer or designer building the canvas. Read completely before writing any component.  
> Last updated: 2026-05-21  
> **Supersedes** the Platform Builder section (Screen P1) of [UI_BUILD_PLAN.md](./UI_BUILD_PLAN.md).  
> All API contracts remain in UI_BUILD_PLAN.md §11.

---

## Table of Contents

1. [The Mental Model — What This Canvas Actually Is](#1-the-mental-model)
2. [The Setup Flow — Order and Logic](#2-the-setup-flow--order-and-logic)
3. [First-Time Experience and Empty State](#3-first-time-experience-and-empty-state)
4. [Setup Guide Strip — Non-Blocking Progress Indicator](#4-setup-guide-strip)
5. [Node Type Catalogue — Full Specification](#5-node-type-catalogue)
6. [The Org Node — Center of Everything](#6-the-org-node--center-of-everything)
7. [Edge Types and Connection Rules](#7-edge-types-and-connection-rules)
8. [Interaction Design — Every Edge Case on the Canvas](#8-interaction-design)
9. [Inline Expansion UX — DB Selection, Model Selection](#9-inline-expansion-ux)
10. [How Org Structure Creates the DB Schema](#10-how-org-structure-creates-the-db-schema)
11. [Configuration Side Panel](#11-configuration-side-panel)
12. [Canvas Toolbar, Palette, and Controls](#12-canvas-toolbar-palette-and-controls)
13. [Status and Visual Encoding](#13-status-and-visual-encoding)
14. [Auto-Layout Rules](#14-auto-layout-rules)
15. [Persistence and Undo/Redo](#15-persistence-and-undoredo)
16. [Nested Pipeline Canvas](#16-nested-pipeline-canvas)
17. [Component Architecture](#17-component-architecture)
18. [API Mapping](#18-api-mapping)
19. [Implementation Phases](#19-implementation-phases)

---

## 1. The Mental Model

### One canvas. One workflow. Everything visible.

The canvas is not a diagram editor. It is the **operating surface of SmartD**. Every thing that SmartD manages — your organization, your document collections, your databases, your AI models, your credentials, your MCP connections — lives as a node on this canvas.

There are no forms hidden in settings pages. There are no dialogs that take you off the canvas. You see everything. You configure everything. You connect everything. On the canvas.

### The three regions of the canvas

```
┌──────────────────────────────────────────────────────────────────────┐
│  SETUP GUIDE →  1. Database ✅  2. Organization ✅  3. Models ⚠  4. Connect     │
├───────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  LEFT REGION                CENTER REGION             RIGHT REGION    │
│  ─────────────              ─────────────             ────────────    │
│  Infrastructure             Organization              Connect         │
│                             (the center)                              │
│  ● Vector DB                ● Org Node                ● MCP Server   │
│  ● Embedding                  └─ Division               ● MCP Server │
│    Model                        └─ Team                              │
│  ● Reranker                       └─ Collection                      │
│  ● LLM                            └─ Collection                      │
│  ● Credential                   └─ Team                              │
│                                    └─ Collection                     │
│                                                                       │
└───────────────────────────────────────────────────────────────────────┘
```

**Left region:** The infrastructure that supports your collections — the database, AI models, credentials.

**Center region:** The Organization is the center of gravity. Everything else exists to serve it. Divisions, Teams, and Collections radiate outward from the Org node.

**Right region:** The connection layer — MCP servers that expose your collections to AI assistants.

### The Org is the center

The Organization node is not just one node among many. It is the root from which the entire topology grows. When you first open the canvas, the Org node is at the visual center of the viewport. Everything else is placed relative to it.

---

## 2. The Setup Flow — Order and Logic

There is a natural order to setting up a SmartD platform. The canvas guides the user through this order without blocking them — the guide is informational, not a wizard gate.

### The recommended order

```
Step 1          Step 2              Step 3             Step 4
────────        ──────────────────  ─────────────────  ─────────────────
Select DB  →    Build Org structure  Select models   →  Connect (MCP)
               (Org → Div → Team    (Embedding,
                → Collection)        Reranker, LLM)
```

**Why this order:**

**Step 1 — Database first** because the database is the physical container for every collection you will create. You need to know where the data lives before you build the structure that creates it. When you configure the DB, SmartD knows the storage path. When you later create Collections, SmartD knows exactly where their vectors will be written.

**Step 2 — Org structure second** because your organizational hierarchy IS your database schema. Every Collection node you create in the canvas corresponds to one Chroma collection in the DB. The hierarchy you design here — which divisions own which teams, which teams own which collections — defines the namespace, the tags, and the access scope for every document you will ever ingest. This is the most important creative step.

**Step 3 — Models third** because models can be shared across all collections. You do not need to pick a model per collection during the initial design. Set the platform-level embedding model and reranker once. The retrieval pipeline (hybrid dense+BM25+CrossEncoder reranking) is fixed — you are only choosing which models feed it, not redesigning the pipeline.

**Step 4 — Connect last** because MCP export makes sense only after you have collections that contain data. Create an MCP Server node, connect it to the collections you want to expose, and copy the connection snippet.

### What happens when you skip steps

The canvas does NOT block. If you try to index a Collection before a DB is configured, the Collection node shows an error badge. If you try to use an LLM without a credential, the LLM node shows a warning. The guide strip shows which steps are incomplete. Everything is visible. Nothing is hidden.

---

## 3. First-Time Experience and Empty State

When a user opens the canvas for the first time (no platform design saved):

### What they see

```
┌─────────────────────────────────────────────────────┐
│  SETUP GUIDE:  1. Database  2. Organization  3. Models  4. Connect    │
├─────────────────────────────────────────────────────┤
│                                                       │
│              Start by selecting your database         │
│              ──────────────────────────────           │
│                        ↓                              │
│         ┌──────────────────────────────────┐         │
│         │  🗄  Vector Database       [▼]   │         │
│         │     Click to select a database   │         │
│         └──────────────────────────────────┘         │
│                                                       │
│         Then build your organization here:            │
│                                                       │
│         ┌──────────────────────────────────┐         │
│         │  🏢  Your Organization            │         │
│         │     Double-click to name it       │         │
│         └──────────────────────────────────┘         │
│                                                       │
│              ↑ These are your starting nodes.         │
│              Drag more from the palette on the left.  │
│                                                       │
└─────────────────────────────────────────────────────┘
```

Two nodes are pre-placed on the canvas at first load:
1. **Vector DB node** (left side) — pre-placed, not yet configured, pulsing a soft blue "attention" ring
2. **Organization node** (center) — pre-placed, showing placeholder text "Your Organization"

No other nodes exist. No edges exist.

The Org node shows a dimmed hint: "Add divisions, teams, and collections to build your structure."

### The first action

The most natural first click is on the Vector DB node, which immediately expands to the DB selection experience (see §9.1). This is the intended first action. The setup guide strip also has a soft animation pointing to it.

---

## 4. Setup Guide Strip

The setup guide strip lives directly below the canvas toolbar. It is always visible. It does not block navigation. It is purely informational.

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Platform setup:  ①✅ Database  →  ②✅ Organization  →  ③⚠ Models  →  ④○ Connect    │
└──────────────────────────────────────────────────────────────────────────┘
```

### Step states

| Symbol | State | What triggers it |
|--------|-------|-----------------|
| `①✅` | Complete | DB configured + connection tested |
| `①⚠` | Partial / issue | DB configured but connection failed |
| `①○` | Not started | DB node has no configuration |
| `①🔄` | In progress | Waiting for test connection result |

### Step definitions

| Step | Label | Complete when |
|------|-------|---------------|
| 1 | Database | Vector DB node has a valid, tested connection |
| 2 | Organization | At least one Collection exists in the hierarchy |
| 3 | Models | Embedding model is installed and assigned |
| 4 | Connect | At least one MCP Server node is configured |

### Interaction

Clicking any step number scrolls and zooms the canvas to highlight the relevant nodes for that step. The highlighted nodes get a soft blue glow for 2 seconds.

The strip is not a wizard. Users can work in any order. The strip just shows what is done and what remains.

---

## 5. Node Type Catalogue

Every node type that exists on the canvas.

### Infrastructure nodes (left region)

| Node | Icon | Quantity | Purpose |
|------|------|----------|---------|
| Vector DB | 🗄 | 1 (platform-wide) | The physical database. All collections live here. |
| Embedding Model | 🧮 | 1+ (usually 1) | Converts text to vectors. Shared across collections. |
| Reranker | 🔀 | 1 (platform-wide) | CrossEncoder reranking. One for the whole platform. |
| LLM | 🤖 | 1+ | Language model for generation. Can be per-collection. |
| Credential | 🔑 | Any | API keys. Linked to cloud models. |

### Hierarchy nodes (center region)

| Node | Icon | Quantity | Purpose |
|------|------|----------|---------|
| Organization | 🏢 | Exactly 1 | Root of everything. Cannot be deleted. |
| Division | ◆ | Any | Groups teams. Carries inherited tags. |
| Team | 👥 | Any | Groups collections. Carries team-level tags. |
| Collection | 📚 | Any | A set of indexed documents. Maps to one Chroma collection in the DB. |

### Connection nodes (right region)

| Node | Icon | Quantity | Purpose |
|------|------|----------|---------|
| MCP Server | ⚡ | Any | Exposes collections to AI assistants via the MCP protocol. |

---

## 6. The Org Node — Center of Everything

The Organization node is the most important node on the canvas. It has special behavior beyond every other node.

### Visual (unconfigured — first time)

```
┌─────────────────────────────────────────────────┐
│                                                   │
│   🏢  Double-click to name your organization     │
│                                                   │
│   ┌───────────────────────────────────────────┐   │
│   │  + Add Division    + Add Team    + Add    │   │
│   │                      Collection directly  │   │
│   └───────────────────────────────────────────┘   │
│                                                   │
└─────────────────────────────────────────────────┘
```

### Visual (configured, with children)

```
┌─────────────────────────────────────────────────┐
│  🏢  Acme Corp                         [⚙]      │
│      4 divisions · 12 teams · 31 collections    │
│      1,847 indexed documents                    │
│      Storage: ChromaDB  ────────────────●       │← edge to DB
└─────────────────────────────────────────────────┘
```

### Inline rename

Double-click the org name → becomes a text input directly on the node. No dialog. No side panel required. Press Enter to save. Esc to cancel. The name validates: non-empty, max 64 characters.

On save: `PATCH /api/workspace/organization { display_name: "New Name" }`

### The Org's connection ports

The Org node has three connection ports on its edges:
- **Right port (hierarchy out):** Connects to Division nodes (auto-wired when Divisions are created)
- **Left port (DB in):** Receives an edge from the Vector DB node (platform DB assignment)
- **Bottom port (models in):** Receives edges from the platform-level Embedding Model and Reranker nodes

These ports show as small colored circles on hover. The bottom ports are "platform-level" connections — they apply to all collections unless overridden on individual Collections.

### What you cannot do to the Org node

- Cannot delete it
- Cannot duplicate it
- Cannot disconnect it from the canvas
- Cannot drag it off the edge of the canvas (it anchors to the viewport center on auto-layout)
- Cannot set its parent (it has no parent)

### Right-click menu on Org node

```
Add Division
Add Team
Add Collection (direct, flat — no division/team)
─────────────────────────────────────────
Rename
Configure (opens side panel)
─────────────────────────────────────────
Collapse all children
Expand all children
─────────────────────────────────────────
Auto layout from here
```

---

## 7. Edge Types and Connection Rules

### Hierarchy edges (Org → Division → Team → Collection)

These edges are **automatically created** when a child node is added. The user never draws them manually — they are wired by the parent/child relationship.

Visual: solid dark line with a small arrow toward the child. Color: `slate-400`.

**Behavior when drag-reparenting:** If a user drags a Team node and drops it onto a different Division, the old edge is removed and a new edge to the new parent is created automatically.

### Assignment edges (Collection → Infrastructure)

These edges represent "this collection uses this resource." The user draws them manually by dragging from a Collection's port to an infrastructure node.

| Edge | Color | Meaning | Port label |
|------|-------|---------|------------|
| Collection → DB | `blue-400` | "stores in" | DB |
| Collection → Embedding Model | `green-400` | "embeds with" | Emb |
| Collection → LLM | `violet-400` | "generates with" | LLM |
| LLM → Credential | `orange-400` | "authenticates via" | Auth |
| Org → DB | `blue-500` bold | "platform DB" | — |
| Org → Embedding Model | `green-500` bold | "platform model" | — |
| Org → Reranker | `slate-500` dashed | "platform reranker" | — |

### Platform-level vs. per-collection assignments

**Platform-level** (Org → Infrastructure): applies to ALL collections that do not have their own assignment.

**Per-collection** (Collection → Infrastructure): overrides the platform default for that specific collection only.

This means a typical setup has:
- One `Org → DB` edge (all collections use this DB)
- One `Org → Embedding Model` edge (all collections use this embedding model)
- Optionally, one `Collection → LLM` edge per collection that needs generation

Visualizing inheritance: If a Collection has no Embedding Model edge, it shows a small badge: "Using platform model: bge-small" (inherited, shown in lighter color).

### Connection rules — what can connect to what

| Source | Can connect to | Cannot connect to |
|--------|---------------|-------------------|
| Org | Vector DB, Embedding Model, Reranker | LLM, Credential, MCP, hierarchy nodes |
| Collection (DB port) | Vector DB | Models, LLMs, Credentials |
| Collection (Emb port) | Embedding Model | DB, LLMs, Credentials |
| Collection (LLM port) | LLM | DB, Models, Credentials |
| LLM | Credential | Everything else |
| MCP Server | Collections | Infrastructure nodes |

Attempting an invalid connection: the target node shows a red ring and the floating edge snaps back. No error dialog — the visual feedback is sufficient.

### One-to-one rules

| Assignment | Rule |
|-----------|------|
| Collection → DB | Maximum 1. Dragging a second disconnects the first. |
| Collection → Embedding Model | Maximum 1. Same rule. |
| Collection → LLM | Maximum 1. Same rule. |
| LLM → Credential | Maximum 1. |
| Org → DB | Maximum 1 (platform DB). |
| Org → Embedding Model | Maximum 1 (platform model). |

One-to-many allowed: One DB can receive edges from multiple Collections. One Model can receive edges from multiple Collections.

---

## 8. Interaction Design

All of these happen **on the canvas**. No navigation away. No full-page modals.

### 8.1 Creating nodes

**Method A — Click [+] on a parent node:**
The fastest way. Each hierarchy node has a [+] button that creates the appropriate child type immediately below it. The new node appears in "draft" state with its name field focused and ready to type.

**Method B — Drag from the palette:**
Drag any node type from the left palette. While dragging, valid parent nodes glow with a blue ring. Drop onto a parent → creates the node connected to that parent. Drop onto empty canvas → creates an unconnected node with a warning badge.

**Method C — Right-click on a parent → "Add [child type]":**
Same result as Method A.

**Draft node state:**
A newly created node has a dashed border and a focused text input for the name. It does not call any API until Enter is pressed. Pressing Esc removes the draft node without any API call.

### 8.2 Inline rename — every node type

Double-click the title/name area of ANY node → the title becomes an editable text field.

- Font size and position stay the same (it looks like editing a sticky note)
- Validation happens in real time:
  - **Collection project_id:** must match `^[a-z0-9][a-z0-9_-]{0,63}$`, shown below the field in red if invalid
  - **All other names:** non-empty, max 64 chars
- Enter → saves → API call → field reverts to text
- Esc → cancels, restores original name
- Click outside → same as Enter (saves if valid, otherwise shows error briefly)

**API calls on rename:**
- Org: `PATCH /api/workspace/organization { display_name }`
- Division/Team/Collection: `PATCH /api/workspace/structure/nodes/:id { display_name }`

### 8.3 Deleting nodes

**Single node:**
- Select node → press Delete key → confirmation appears inline (not a full dialog, a small popover on the node):

For a leaf Collection:
```
Delete "RFP 2025"?
○ Archive data   ● Delete permanently
[Cancel]  [Delete]
```

For a parent node (Division with children):
```
Delete "Sales Division"?
This contains 2 teams and 5 collections.
○ Move children to parent
○ Archive all children's data
● Delete everything permanently (cannot undo)
[Cancel]  [Delete]
```

- Right-click → Delete also works

**What cannot be deleted:**
- The Organization node (Delete key does nothing; menu item is grayed out)
- A Vector DB node that has active Collections pointing to it (show error: "Disconnect all collections first")
- The last Embedding Model if Collections are using it (same error)

### 8.4 Moving / Reparenting

**Within a parent (reorder):**
Drag a child node up or down along its siblings. A blue insertion line shows where it will land. Drop → reorders. Calls `POST /api/workspace/structure/nodes/:id/move { sort_order: newIndex }`.

**To a different parent (reparent):**
Drag a node → while dragging, valid new parents glow blue. Invalid parents show no highlight. Drop on a valid parent → moves the node and updates the edge.

Valid reparenting:
- Division can move to another Organization (there is only one Org, so this is reorder only)
- Team can move to any Division
- Collection can move to any Team
- A node cannot move to one of its own descendants

Drop on an invalid target → the node springs back to its original position with a brief red flash.

### 8.5 Connecting infrastructure

Hover over a Collection node → three small colored port circles appear on the right edge:
- Blue circle (top): DB port
- Green circle (middle): Embedding Model port
- Violet circle (bottom): LLM port

Drag from any port → a colored floating edge follows the cursor. Compatible target nodes highlight. Drop on a compatible node → edge created and assignment saved.

For platform-level connections (Org to DB/Model), the same port system exists on the Org node's left and bottom edges.

**Disconnecting:**
- Click an edge → a small × button appears at the midpoint of the edge
- Click × → edge removed, assignment cleared
- Or right-click edge → "Disconnect"

### 8.6 Multi-select

- Ctrl+Click individual nodes to add to selection
- Drag on empty canvas area → marquee box-select
- Selected nodes get a blue ring
- With multiple nodes selected:
  - Drag any selected node → all selected nodes move together
  - Delete → deletes all selected (with a single confirmation: "Delete 5 nodes?")
  - Right-click → "Move all to…" opens a parent picker dropdown

### 8.7 Tags (Division/Team/Collection)

Tags are editable inline via a chip editor that appears in the node when it is expanded or in the side panel. Default tags on a Division cascade automatically to all Teams and Collections under it.

Chips show as: `team=engineering` `year=2025`

On a Collection node that inherits tags from its Team:
- Inherited chips shown in a lighter color with a small lock icon
- Custom chips shown normally
- Clicking a custom chip → edits it inline
- Clicking an inherited chip → shows "Inherited from [parent name]" tooltip — cannot edit here

### 8.8 Keyboard shortcuts

| Shortcut | Action |
|----------|--------|
| Double-click node title | Inline rename |
| Enter (while naming) | Save |
| Esc (while naming) | Cancel |
| Delete / Backspace (selected) | Delete node |
| Ctrl+Z | Undo |
| Ctrl+Y / Ctrl+Shift+Z | Redo |
| Ctrl+A | Select all |
| Ctrl+D (selected) | Duplicate |
| F | Fit view |
| + (right-click) | Add child node |
| Ctrl+Shift+A | Auto layout |
| Space + drag | Pan |
| Scroll | Zoom |

### 8.9 Right-click context menus

**On Org node:**
```
Rename
Add Division
Add Team  (flat, directly under Org)
Add Collection  (flat, directly under Org)
─────────────────────────────────
Configure
Collapse all
Expand all
Auto layout
```

**On Division node:**
```
Rename
Add Team
─────────────────────────────────
Set color  ▶  ○ Slate ○ Indigo ○ Emerald ○ Amber ○ Rose ○ Violet
Edit tags
─────────────────────────────────
Move to top
Move to bottom
Duplicate structure (no data)
─────────────────────────────────
Delete...
```

**On Team node:**
```
Rename
Add Collection
─────────────────────────────────
Edit tags
─────────────────────────────────
Move to top / Move to bottom
Duplicate
─────────────────────────────────
Delete...
```

**On Collection node:**
```
Rename
Open file manager  (Library Operate — Sheet overlay)
Open pipeline editor  (Library Pipeline canvas)
─────────────────────────────────
Index now
Rebuild from scratch...
View passages
─────────────────────────────────
Edit tags
Configure
─────────────────────────────────
Duplicate
Export for MCP
─────────────────────────────────
Delete...
```

**On infrastructure node (DB, Model, LLM, Credential):**
```
Configure
Test connection
─────────────────────────────────
Show linked collections
─────────────────────────────────
Duplicate
Remove
```

**On an edge:**
```
Disconnect
```

**On empty canvas:**
```
Add Division
Add Team
Add Collection
─────────────────────────────────
Paste
─────────────────────────────────
Auto layout
Fit view
```

---

## 9. Inline Expansion UX

The canvas avoids full-page modals and context-switching. Complex selections (choosing a DB type, choosing a model) happen via **inline floating panels** that expand from the node itself.

### 9.1 DB Node Expansion — Selecting the Database

When the user clicks on the Vector DB node for the first time (unconfigured state):

The node expands **downward** into a floating selection card that is visually connected to the node (like a dropdown opening from it):

```
┌──────────────────────────────────────────────────┐
│  🗄  Vector Database                              │
├──────────────────────────────────────────────────┤
│  Choose your database engine:                     │
│                                                   │
│  ┌────────────────────┐  ┌────────────────────┐  │
│  │  🗄 ChromaDB       │  │  PostgreSQL        │  │
│  │                    │  │  + pgvector        │  │
│  │  Local storage.    │  │  Coming soon       │  │
│  │  Single node.      │  │                    │  │
│  │  ✅ Ready to use   │  │  🔒 Unavailable     │  │
│  │                    │  │                    │  │
│  │  [Select ▶]        │  │                    │  │
│  └────────────────────┘  └────────────────────┘  │
│                                                   │
│  ┌────────────────────┐  ┌────────────────────┐  │
│  │  Qdrant            │  │  Weaviate          │  │
│  │  Coming soon       │  │  Coming soon       │  │
│  │  🔒 Unavailable    │  │  🔒 Unavailable    │  │
│  └────────────────────┘  └────────────────────┘  │
└──────────────────────────────────────────────────┘
```

After clicking "Select ▶" on ChromaDB, the card morphs to the configuration step:

```
┌──────────────────────────────────────────────────┐
│  🗄  ChromaDB — Configuration                     │
├──────────────────────────────────────────────────┤
│                                                   │
│  Data path                                        │
│  ┌────────────────────────────────────┐           │
│  │  ./data/vector_db                  │ [Browse]  │
│  └────────────────────────────────────┘           │
│  Where ChromaDB stores your collection files.     │
│                                                   │
│  Encryption at rest                               │
│  ○ Off  ● On                                      │
│  ┌────────────────────────────────────┐           │
│  │  [Encryption key — 32 byte base64] │           │
│  └────────────────────────────────────┘           │
│                                                   │
│  [Test connection]   [← Back]   [Save ▶]          │
└──────────────────────────────────────────────────┘
```

After clicking "Test connection", a status line appears inline:
- `✅ Connected — path writable, 0 existing collections` → [Save ▶] becomes enabled
- `✗ Cannot write to path — check permissions` → error inline, [Save ▶] stays disabled

After "Save ▶":
- The floating panel collapses
- The DB node settles into its compact configured form
- The setup guide strip marks Step 1 as ✅
- An edge is auto-drawn from the DB node to the Org node

### 9.2 Embedding Model Node Expansion — Selecting a Model

When the user clicks the Embedding Model node (unconfigured):

```
┌──────────────────────────────────────────────────────────┐
│  🧮  Embedding Model — Select                             │
├──────────────────────────────────────────────────────────┤
│  [Search models...                              ]         │
│                                                           │
│  Local models (offline, run on your machine)              │
│  ┌──────────────────────────────────────────────────────┐ │
│  │  BAAI/bge-small-en-v1.5                              │ │
│  │  384 dims · ~500 MB RAM · Fast · ✅ Installed        │ │
│  │  Good for: general purpose, limited hardware         │ │
│  │                                              [Select] │ │
│  ├──────────────────────────────────────────────────────┤ │
│  │  BAAI/bge-base-en-v1.5                               │ │
│  │  768 dims · ~1.5 GB RAM · High quality               │ │
│  │  Good for: quality-critical search                   │ │
│  │                                     [Download first] │ │
│  ├──────────────────────────────────────────────────────┤ │
│  │  BAAI/bge-large-en-v1.5                              │ │
│  │  1024 dims · ~3 GB RAM · Best quality                │ │
│  │                                     [Download first] │ │
│  └──────────────────────────────────────────────────────┘ │
│                                                           │
│  Cloud models (requires API key)                          │
│  ┌──────────────────────────────────────────────────────┐ │
│  │  text-embedding-3-small (OpenAI)                     │ │
│  │  1536 dims · No local RAM · Fast                     │ │
│  │                                              [Select] │ │
│  ├──────────────────────────────────────────────────────┤ │
│  │  text-embedding-004 (Gemini)                         │ │
│  │  768 dims                                            │ │
│  │                                              [Select] │ │
│  └──────────────────────────────────────────────────────┘ │
│                                                           │
│  ⚠ Changing the model after indexing requires            │
│  re-ingesting all documents.                             │
└──────────────────────────────────────────────────────────┘
```

Clicking "Download first": the button becomes a progress bar inline. After download completes, the row shows ✅ Installed and [Select] appears.

Clicking "Select": panel collapses, model node shows the selected model name, setup guide Step 3 progresses.

### 9.3 LLM Node Expansion

Same expansion pattern. Shows:
- Provider picker: Anthropic / OpenAI / Ollama / OpenAI-Compatible
- After provider selected: model name input (or dropdown if API key is already set)
- API key field (if cloud provider) — links to a Credential node

### 9.4 Collection Node — Quick-Expand

When a Collection is zoomed in or when the user clicks the expand chevron, the collection card shows its full detail inline on the canvas (no side panel required for common actions):

```
┌────────────────────────────────────────────────┐
│  📚  RFP Knowledge Base 2025             [×]   │
│  ──────────────────────────────────────────    │
│  ● 247 chunks · 12 docs · 2h ago              │
│                                                │
│  DB:    ChromaDB (platform)           [change] │
│  Model: bge-small (platform)          [change] │
│  LLM:   Not connected         [+ Connect LLM]  │
│                                                │
│  Tags:  team=sales  year=2025  [+ add]         │
│                                                │
│  [Index now]  [Open files ↗]  [Pipeline ↗]    │
└────────────────────────────────────────────────┘
```

Everything here is clickable without leaving the canvas. "Index now" starts ingest. "Open files ↗" opens the Library Operate sheet. "Pipeline ↗" navigates to the Library Pipeline canvas.

---

## 10. How Org Structure Creates the DB Schema

This is a critical concept that developers must understand before building the canvas.

### Collections ARE Chroma collections

Every Collection node in the canvas has a `project_id` field (e.g., `rfp-2025-sales`). This `project_id` is the Chroma collection name. When you create a Collection node on the canvas and click Apply, SmartD creates a Chroma collection with that exact name inside the DB path you configured.

The canvas is therefore a **schema designer for ChromaDB**. Building the org hierarchy IS designing your vector database structure.

### What "Apply" does at the DB level

When the user clicks the [Apply] button on the canvas toolbar:

1. For each Collection node that is new (not yet applied): `POST /api/projects { project_id, display_name }` → this creates the project manifest
2. `POST /api/projects/:id/apply` → this creates the Chroma collection and writes the manifest
3. For each Collection that was modified: `PATCH /api/projects/:id` → updates the manifest
4. For each Collection that was deleted: `DELETE /api/projects/:id` → removes the collection (with the chosen cascade option)

### The DB node counter

The Vector DB node shows a live count of how many collections it manages:

```
┌────────────────────────────────────┐
│  🗄  ChromaDB                [⚙]  │
│      Path: ./data/vector_db        │
│      31 collections managed        │
│      ● Connected                   │
└────────────────────────────────────┘
```

"31 collections managed" = the number of Collection nodes on the canvas that point to this DB. This number updates live as you add/remove Collection nodes.

### Inherited configuration flows downward

When you set a property on a parent node, it flows down to all children unless overridden:

```
Organization  ──── DB path: ./data/vector_db
    └── Division "Sales"  ──── tags: dept=sales
            └── Team "APAC"  ──── tags: region=apac
                    └── Collection "RFP 2025"
                        Effective config:
                        - DB: ./data/vector_db (from Org)
                        - Tags: dept=sales (from Division) + region=apac (from Team)
                        - Model: bge-small (from Org's platform setting)
```

A Collection shows inherited settings in a lighter color with a "Inherited from [ancestor]" tooltip.

---

## 11. Configuration Side Panel

The right-side panel (360px wide) opens when a node is selected. It complements inline editing — it shows all properties, including advanced ones that do not appear in the inline expansion.

### When to use panel vs. inline expansion

| Interaction | Use |
|-------------|-----|
| Rename | Always inline (double-click) |
| Quick status / key properties | Inline expanded node card |
| Full config with all advanced fields | Side panel |
| DB type selection | Inline expansion (see §9) |
| Model selection | Inline expansion (see §9) |

### Panel contents by node type

**Collection panel (most detailed):**
- Display name
- Project ID (locked after first ingest — shows "Re-ingest required to change" if attempted)
- Search stack
- Ingest settings: chunk size (default 512), overlap (default 64), batch size
- File formats: PDF ☑ Word ☑ Excel ☑ TXT ☑ Markdown ☑
- AI enrichment: toggle (grayed if no LLM connected)
- Corpus tags: full tag editor with inherited tags shown as read-only
- [Open Pipeline Editor] → navigates to `/libraries/:id/pipeline`
- [Index Now] → starts ingest
- [Rebuild from scratch] → confirmation required
- [View Passages] → passage preview sheet

**Division panel:**
- Display name
- Color (6-color picker)
- Default tags (key-value chip editor)
- Statistics: teams count, collections count, total documents

**Team panel:**
- Display name
- Default tags (especially `team=` value)
- Inherited tags from Division (read-only)
- Statistics: collections count, total documents

### Unsaved changes

If the user edits the side panel and clicks a different node: a popover on the current node asks "Save changes?" [Save] [Discard] [Stay].

---

## 12. Canvas Toolbar, Palette, and Controls

### Top toolbar

```
[≡]  SmartD  ›  Platform                    [Undo][Redo]    [Save]  [Apply ▶]
     [F][–][75%][+][Grid]   [Auto layout]
```

| Button | Action | API |
|--------|--------|-----|
| [Save] | Saves current canvas layout (positions + design JSON) | `PUT /api/builder/platform/design` |
| [Apply ▶] | Validates + creates/updates all DB collections and manifests | `POST /api/builder/platform/design/compile` |
| [Auto layout] | Reflows nodes to the canonical hierarchy layout | (client-side dagre) |
| [F] | Fit all nodes in viewport | (client-side ReactFlow) |
| [–] [+] | Zoom out/in | (client-side) |
| [Grid] | Toggle snap-to-grid | (client-side) |

**[Apply ▶] behavior:**
1. Button shows a spinner: "Applying…"
2. Shows a preview panel listing changes: "3 new collections will be created, 1 updated, 0 deleted"
3. User confirms → API calls proceed
4. Errors appear as inline badges on the affected nodes
5. Success: brief "Applied ✅" toast

### Left palette sidebar

```
┌─────────────────────┐
│ [←]  Add nodes      │
├─────────────────────┤
│ STRUCTURE           │
│ ▓▓ Division         │← drag handle
│ ▓▓ Team             │
│ ▓▓ Collection       │
├─────────────────────┤
│ INFRASTRUCTURE      │
│ ▓▓ Vector DB        │
│ ▓▓ Embedding Model  │
│ ▓▓ Reranker         │
│ ▓▓ LLM              │
│ ▓▓ Credential       │
├─────────────────────┤
│ CONNECT             │
│ ▓▓ MCP Server       │
└─────────────────────┘
```

Hovering any palette item shows a tooltip with:
- What this node is
- When you need it
- Whether it's a platform-level or per-collection concept

### Minimap (bottom-right)

Always visible. Color coding:
- Gray: Organization
- Indigo-dark: Division
- Indigo-medium: Team
- Blue: Collection
- Teal: Vector DB
- Green: Embedding Model
- Violet: LLM
- Orange: Credential
- Amber: MCP Server

Click minimap area → pans to that area.

---

## 13. Status and Visual Encoding

### Collection node status (left-edge colored bar)

| Color | Meaning | When |
|-------|---------|------|
| `emerald-500` solid | Indexed, up to date | Has chunks, no stale files |
| `amber-400` solid | Stale | Source files modified since last index |
| `blue-500` pulsing | Indexing in progress | Active ingest job |
| `red-500` solid | Last ingest failed | Job returned error |
| `slate-300` solid | Never indexed | chunk_count = 0, never run |
| `slate-200` dashed | Not configured | No DB or no model assigned |

### Infrastructure node status badges

| Node | Good | Warning | Error |
|------|------|---------|-------|
| Vector DB | ● Connected | ⚠ Path not writable | ✗ Not found |
| Embedding Model | ✅ Installed | ⬇ Not installed | ⚠ Dimension mismatch |
| Reranker | ✅ Loaded | ⬇ Not installed | ✗ Load failed |
| LLM | ✅ Connected | ⚠ No credentials | ✗ Auth failed |
| Credential | ✅ Tested | ⚠ Not tested | ✗ Test failed |
| MCP Server | ● Running | — | ✗ Failed to start |

### Edge health colors

| State | Visual |
|-------|--------|
| Both endpoints healthy | Solid line, type color |
| Target node has warning | Dashed line |
| Target node has error | Red dashed line |
| Disconnected/floating | Gray dotted line with tooltip "Click to reconnect" |

### The "not configured" pattern

Any Collection that is missing a required connection shows:
- Its port dots as dashed outlines (instead of solid)
- A small warning badge: "⚠ No DB" or "⚠ No model"
- The collection left border is dashed slate-200

---

## 14. Auto-Layout Rules

When "Auto Layout" is clicked:

### Hierarchy region (center)

Uses `@dagrejs/dagre` with `rankdir: 'LR'` (left to right):
- Organization: leftmost, vertically centered
- Divisions: next column to the right, evenly spaced vertically
- Teams: next column, grouped under their Division with vertical gaps between groups
- Collections: rightmost column, grouped under their Team

Spacing: 80px horizontal between levels, 60px vertical between siblings.

### Infrastructure region (left side)

Infrastructure nodes arrange in a vertical stack to the LEFT of the Org:
- Vector DB: top
- Embedding Model: middle-top
- Reranker: middle
- LLM: middle-bottom
- Credential: bottom

Edges from infrastructure to the Org/Collections route left-to-right.

### MCP Server region (right side)

MCP Server nodes arrange in a vertical stack to the RIGHT of the Collections column.

### Confirm before re-running

If the user has manually positioned nodes, Auto Layout shows a brief confirmation: "Reset all custom positions?" [Reset] [Cancel]. The user's manual layout is never silently overwritten.

---

## 15. Persistence and Undo/Redo

### Auto-save

Every change to node content (rename, tag edit, connect/disconnect, create/delete) auto-saves to the backend after a **2-second debounce**. Node position changes (dragging nodes on the canvas) auto-save separately after **5-second debounce** (position changes are cheap and frequent).

Auto-save indicator: a small "Saving…" text in the top bar, replaced by "Saved" after 1s. If auto-save fails: a persistent "⚠ Not saved" badge with a [Retry] button.

### Undo / Redo

- 20-step history in memory
- Every user action = one undo step
- Undo/redo is **canvas-local** — it does not undo API calls. If you create a node (which calls the API), then undo (which removes it from the canvas), the backend still has the record. [Apply] will reconcile.
- History is cleared on page reload

### Design JSON format

The saved design includes two things:
1. **Canvas layout**: node positions, infrastructure node identities, edge layout
2. **Workspace structure**: derived from `GET /api/workspace/structure` (source of truth — not duplicated in the design JSON)

On load: workspace structure is fetched from the API, canvas positions are fetched from the design JSON, then merged.

---

## 16. Nested Pipeline Canvas

Double-clicking a Collection node (or clicking "Open Pipeline Editor" in its context menu) navigates to `/libraries/:id/pipeline` — the Library Pipeline canvas.

This is the existing `LibraryBuilder.jsx` with its 6 blocks: **Sources → Chunking → Index → Search → Generator → Connect**.

### Breadcrumb navigation

The Library Pipeline toolbar shows:
```
[← Platform]  SmartD  ›  Sales Division  ›  APAC Team  ›  RFP 2025
```

Clicking "← Platform" returns to `/builder` with the canvas scrolled/zoomed to the Collection node that was last active.

### What is NOT in the Library Pipeline

The Library Pipeline does NOT manage:
- File upload (that is Library Operate — accessible via the ↗ button on the Collection node)
- Org hierarchy structure
- DB or model selection (those are platform-level, configured on the Platform Canvas)

---

## 17. Component Architecture

### File structure

```
ui/src/pages/builder/
├── PlatformCanvas.jsx              ← Root canvas component (main entry point)
├── nodes/
│   ├── OrgNode.jsx                 ← Special — no delete, no parent, inline edit
│   ├── DivisionNode.jsx
│   ├── TeamNode.jsx
│   ├── CollectionNode.jsx          ← Most complex — has status, ports, quick-expand
│   ├── VectorDbNode.jsx            ← Inline expansion for DB selection
│   ├── EmbeddingModelNode.jsx      ← Inline expansion for model selection
│   ├── RerankerNode.jsx
│   ├── LlmNode.jsx
│   ├── CredentialNode.jsx
│   └── McpServerNode.jsx
├── edges/
│   ├── HierarchyEdge.jsx
│   └── AssignmentEdge.jsx
├── panels/
│   ├── OrgPanel.jsx
│   ├── DivisionPanel.jsx
│   ├── TeamPanel.jsx
│   ├── CollectionPanel.jsx
│   ├── VectorDbPanel.jsx
│   ├── ModelPanel.jsx
│   ├── LlmPanel.jsx
│   ├── CredentialPanel.jsx
│   └── McpServerPanel.jsx
├── expansions/                     ← Floating inline expansion cards (see §9)
│   ├── DbTypeSelector.jsx          ← DB type picker + configure
│   ├── ModelSelector.jsx           ← Model list + download + select
│   └── LlmProviderSelector.jsx
├── dialogs/
│   ├── DeleteNodeDialog.jsx        ← Cascade options (inline popover)
│   └── ApplyPreviewDialog.jsx      ← Shows what Apply will change
├── SetupGuideStrip.jsx             ← Non-blocking setup progress
├── PaletteSidebar.jsx
├── CanvasToolbar.jsx
└── EmptyStateOverlay.jsx           ← First-time experience
```

### Key hooks

```
ui/src/hooks/
├── usePlatformCanvas.js            ← ReactFlow node/edge state + undo/redo
├── useWorkspaceTree.js             ← TanStack Query for /api/workspace/structure
├── useCanvasAutoSave.js            ← Debounced save + dirty tracking
├── useNodeStatus.js                ← Polls collection status + model install status
├── useSetupGuide.js                ← Computes which steps are complete
└── useDragFromPalette.js           ← Palette drag-and-drop logic
```

### ReactFlow node type registry

```js
// PlatformCanvas.jsx
const nodeTypes = {
  org: OrgNode,
  division: DivisionNode,
  team: TeamNode,
  collection: CollectionNode,
  vectorDb: VectorDbNode,
  embeddingModel: EmbeddingModelNode,
  reranker: RerankerNode,
  llm: LlmNode,
  credential: CredentialNode,
  mcpServer: McpServerNode,
}

const edgeTypes = {
  hierarchy: HierarchyEdge,
  assignment: AssignmentEdge,
}
```

---

## 18. API Mapping

Every canvas action and its backend call(s).

| Canvas action | API call | When |
|--------------|----------|------|
| Configure DB path | `PUT /api/config { VECTOR_DB_PATH }` | On "Save" in DB expansion panel |
| Rename Org | `PATCH /api/workspace/organization { display_name }` | On Enter after inline rename |
| Create Division | `POST /api/workspace/structure/nodes { type:"division", display_name, parent_id }` | On new node save |
| Create Team | `POST /api/workspace/structure/nodes { type:"team", display_name, parent_id }` | On new node save |
| Create Collection | `POST /api/workspace/structure/nodes` then `POST /api/projects` | On new node save |
| Rename any node | `PATCH /api/workspace/structure/nodes/:id { display_name }` | On Enter |
| Move node (reorder/reparent) | `POST /api/workspace/structure/nodes/:id/move { parent_id, sort_order }` | On drag end |
| Delete node | `DELETE /api/workspace/structure/nodes/:id?cascade=&hard_project=` | After confirmation |
| Set Division color/tags | `PATCH /api/workspace/structure/nodes/:id { default_tags }` | On panel Save |
| Connect Collection → DB | Updates collection manifest — `PATCH /api/projects/:id` | On edge create |
| Connect Collection → Model | `PATCH /api/projects/:id { embedding_model }` | On edge create |
| Connect Collection → LLM | `PATCH /api/projects/:id { llm_provider, llm_model }` | On edge create |
| Select embedding model | `PUT /api/config { EMBEDDING_MODEL }` (platform level) | On model select |
| Download model | `POST /api/models/download { model_id }` | On Download button |
| Save credential | `POST /api/builder/credentials` | On credential panel Save |
| Test credential | `POST /api/builder/credentials/:id/test` | On Test button |
| Index collection | `POST /api/ingest/start` (with active project) | On "Index now" |
| Apply canvas | `POST /api/builder/platform/design/compile` | On [Apply ▶] |
| Save canvas layout | `PUT /api/builder/platform/design { design }` | Auto-save |

---

## 19. Implementation Phases

Implement strictly in this order. Each phase is independently shippable.

### Phase 1 — Hierarchy on canvas (replace StructureTree side panel)

Build `OrgNode`, `DivisionNode`, `TeamNode`, `CollectionNode`. Load workspace structure from API and render as ReactFlow canvas. Implement all hierarchy interactions: inline rename, drag-to-reparent, delete with cascade dialog, create child with the [+] button.

**Goal:** The existing StructureTree + StructureToolbar + StructureNodePanel side-panel functionality is now fully available on the canvas. Zero regressions. Users can build any org hierarchy they want, entirely on the canvas.

### Phase 2 — Infrastructure nodes and DB-first setup

Build `VectorDbNode` with the inline DB type selection expansion (§9.1). Build `EmbeddingModelNode` with inline model selector (§9.2). Build `RerankerNode`, `LlmNode`, `CredentialNode`. Add the `SetupGuideStrip`. Add the `EmptyStateOverlay` for first-time users. Implement assignment edges.

**Goal:** A new user lands on the canvas, sees the setup guide, clicks the DB node, picks ChromaDB, configures a path, builds their org, picks a model — all without leaving the canvas.

### Phase 3 — Collection status and DB schema awareness

Poll collection statuses. Status colors on nodes. The DB node shows live collection count. The "Apply" preview dialog shows exactly what will be created/changed in the DB. Inherited config visualization (showing which settings flow from parent to Collection).

**Goal:** Users can see their data health at a glance. The canvas shows which collections are stale and need re-indexing.

### Phase 4 — Palette sidebar + full drag-from-palette

Draggable palette for all node types. Drop-zone highlighting. Draft node state on drop. Full right-click context menus.

**Goal:** Power users can build the full topology entirely by dragging from the palette, with no need to use the [+] buttons.

### Phase 5 — MCP Server node + auto-layout + polish

`McpServerNode`. Auto-layout via dagre. Undo/redo. Auto-save with dirty indicator. Minimap. Keyboard shortcuts. Canvas position persistence across sessions.

**Goal:** The canvas is the complete, polished, production-ready platform configuration surface.

---

*Specification written: 2026-05-21. Implementation starts with Phase 1 — it is a surgical replacement of the StructureTree side panel with a canvas-native equivalent, using existing API contracts and the existing ReactFlow instance in PlatformBuilder.jsx.*
