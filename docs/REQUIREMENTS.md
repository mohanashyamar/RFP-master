# SmartD — Product Requirements

> **Target state** for the multi-organization RAG platform. Use this document to review scope
> before implementation. When code and this doc disagree during build, **this doc wins**
> until explicitly updated.

**How to read this doc**

| Section | Purpose |
|---------|---------|
| [Tenancy](#tenancy-and-isolation-nonnegotiable) · [Vector model](#vector-storage-and-rag-structure-target-model) | Non-negotiable rules |
| [§1–§10](#1-platform-operator) | User stories by area |
| [§8](#8-hierarchy-change-scenarios-structure--index-alignment) | Structure ↔ index alignment (moves, deletes, tags) |
| [§11](#11-scenario-catalog-what-if-analysis) | **What-if catalog** — edge cases across the whole platform |
| [Isolation checklist](#isolation-checklist-acceptance) | Acceptance pass/fail |

---

## Tenancy and isolation (non‑negotiable)

Two different rules — do not confuse them.

### Outside the organization: **no crossover**

**Organization** is the only **hard** boundary on the platform.

| Must never cross orgs | Examples |
|----------------------|----------|
| Structure tree | Org A’s divisions/teams/collections are invisible in Org B’s canvas and APIs |
| Platform config | `platform.design` per `org_id` only |
| Query / generate results | Passages and answers from Org A never appear when querying Org B |
| Ingest jobs | Writing indexes for Org A never touches Org B’s `vector_db` |
| UI context | Active org switch is the wall; no mixed org library lists |

**Zero org crossover** — full stop.

### Inside the organization: **crossover is normal**

Within one org, **divisions, teams, and collections are meant to work together**. Crossover
here means spanning parts of the **same** tree, not leaking to another tenant.

| Within-org crossover (allowed & expected) | Examples |
|-------------------------------------------|----------|
| **Query scope** | Org-level search fans out to every collection in the org; division/team scope includes all descendant collections |
| **Structure** | Move a collection from Team A to Division B; reorganize freely |
| **Platform compile** | Defaults can apply to all collections under that org |
| **Shared operator view** | One canvas shows the whole org tree; Ask can search across many collections in one answer |
| **Tags / hierarchy** | Inherited tags from division/team ancestors apply to collections below them |

Optional **focus** on a division or team in the UI is a convenience (default parent for
“add collection”, narrower default query scope). It is **not** a hard silo like org tenancy.

**Active organization (UI / API context):** The org the operator is working in. Everything
below — divisions, teams, collections — may interact **within** that org.

**Running organization (runtime):** An org whose vector store and retrieval context can be
warmed in memory. **Multiple orgs may run at the same time.** Starting or stopping one org
must not corrupt another org’s data.

---

## Vector storage and RAG structure (target model)

**Not** one vector database per collection. **One vector database per organization.**

| Level | Storage | Role |
|-------|---------|------|
| **Organization** | **Single** persistent vector store (e.g. `projects/_workspace/orgs/<org_id>/vector_db`) | Hard boundary on disk and at query time |
| **Collection** | **Logical** RAG unit inside that store | Own `kb.project.yaml` / `library.design.yaml` for pipeline settings (chunking, prompts, etc.) — **not** a separate Chroma path per collection |
| **Division / team** | **Structure only** (workspace tree nodes) | No separate vector DB; scope is enforced with **metadata filters** on chunks |

### What “RAG structure maintained” means

The workspace tree (`workspace.yaml` + `org_id` on nodes) is the **source of truth** for how
knowledge is organized. That structure must stay aligned with what is indexed and retrieved:

1. **On ingest**, every chunk is written to the **org’s** vector store with metadata that
   records at least: `org_id`, `project_id` (collection), `structure_node_id` (collection
   node id), and placement in the tree (ancestor node ids and/or inherited **default tags**
   copied from `workspace.yaml` at ingest time).

2. **On move/rename** in the hierarchy, update structure in `workspace.yaml` and **update
   or remap chunk metadata** (or explicit Re-tag / re-ingest) so division/team/collection
   scope stays correct — without copying data to a new physical database. Scenario matrix:
   [§8](#8-hierarchy-change-scenarios-structure--index-alignment).

3. **On query**, scoped search (org / division / team / collection) runs against the
   **same org vector DB**, applying filters derived from the **current tree** — not by
   opening a different database per collection.

4. **Crossover within the org** is implemented as **one retrieval surface** (one DB, filtered
   by scope), not as merging results from many unrelated `projects/<id>/vector_db` folders.

### Per-collection config vs per-org index

| Artifact | Per collection | Per organization |
|----------|----------------|------------------|
| `library.design.yaml`, `kb.project.yaml` | Yes — pipeline and manifest for that library | Platform defaults in `platform.design` |
| Vector embeddings / Chroma files | **No** (target) | **Yes** — one index for the whole org |
| BM25 / sparse sidecar (if used) | Under org store, partitioned by metadata | Same org path |

### Implementation note (current codebase)

Today many installs still use **legacy per-collection paths**
(`projects/<project_id>/vector_db`). That is **not** the target model in this document.
Migration and kernel/API work should move to **per-org vector storage** with structure-aware
metadata while keeping collection-level manifests for builder/ingest configuration.

**Hierarchy changes:** Divisions, teams, and collections may be added, renamed, moved, or
deleted **at any time** inside the org. Moving a collection updates structure and inherited
tags; **chunks remain in the org vector DB** with updated scope metadata (no new physical DB).

Detailed behavior for each scenario: [§8 Hierarchy change scenarios](#8-hierarchy-change-scenarios-structure--index-alignment).

---

## Core vision

> As a platform operator, I want to host multiple independent organizations on one SmartD
> instance. **Each org is fully isolated from every other org.** Inside an org, divisions,
> teams, and collections form one connected hierarchy — query and operations can cross
> those levels freely **within that org only**.

---

## Delivery phasing (who uses the UI)

### Now — central platform dashboard (this build)

One **operator-facing** product (RAG Studio on port 3000) with a **central Dashboard** as
the home for managing **all organizations**:

| Surface | Who | Purpose |
|---------|-----|---------|
| **Dashboard** | Platform operator | List every org; start/stop; open an org; edit its structure (divisions, teams, collections); link disk libraries |
| **Platform builder** | Platform operator | Per-org canvas and `platform.design` (org selector) |
| **Libraries / Ask** | Platform operator | Work inside the **active org** context — same UI, scoped by selected org |

There is **no separate login or product URL per organization** in this phase. The operator
switches **active org** in the central UI and all builder/query surfaces respect that boundary.

Backend isolation (org id on nodes, per-org config, scoped APIs) is built **now** so a
future org-facing UI can plug in without redesigning tenancy.

### Later — organization-owned experience (not this build)

Give each organization **their own** scoped access to run and change **only their** RAG
systems (structure, libraries, ingest, query, MCP) without seeing other tenants. Likely
includes:

- Authentication and RBAC (org admin vs platform operator)
- Optional dedicated entry or branded view per org
- Policies for what an org admin may change vs what remains operator-only

**Do not block the current build on org self-service UX.** Design APIs and isolation as if
org admins will arrive later; ship the **central dashboard** first.

---

## 1. Platform operator

*Runs the SmartD instance and provisions organizations — primary user of the UI in phase 1.*

**As a platform operator, I want to:**

- Create an organization (name + unique `org_id`) with its own workspace slice, empty or
  template hierarchy, and its own `platform.design` under `projects/_workspace/orgs/<org_id>/`.

- **Start** an organization so **all** collections under that org are warmed for fast query,
  without stopping or evicting another org that is already running.

- **Stop** an organization so only **that** org’s collections leave memory; disk data and
  other orgs’ warm state are unchanged.

- Run **several organizations simultaneously**, with clear status per org (running / stopped,
  warmed count, cache warning if memory cap applies).

- **Open** (activate) an organization for editing in the UI without necessarily stopping
  other running orgs — activation is **context**, not “only one org may exist in memory.”

- Delete an organization with explicit confirmation, optionally archiving or hard-deleting
  its collections and indexes.

- Use a **central Dashboard** as the main control plane: org list, run state, collection
  counts, and drill-down into each org’s structure — **not** a flat list of every disk
  project mixed across orgs.

- Switch **active org** from the Dashboard (or header) and have Platform builder, Libraries,
  and Ask automatically scoped to that org — still one app, one operator, many tenants.

*Edge cases (create/delete/start/active org): [§11.2–§11.3](#112-active-org-ui-context-and-navigation).*

---

## 2. Organization structure

*Hierarchy inside one organization — mirrors how the business is organized.*

**As an organization admin, I want to:**

- Build a **free tree**: organization root → divisions → teams → collections (collections
  may also sit directly under the org root or under another collection).

- **Add, rename, and delete** divisions and teams at any time, and **move** any non-root
  node (including collections) to a new parent, without re-indexing or losing documents.

- **Sync unlinked libraries**: attach disk projects that belong to **this org only** into
  this org’s tree (never into another org’s tree).

- **Work inside one org at a time in the UI**, but see the **full org tree** (all divisions,
  teams, and collections) — crossover between those nodes is normal when building or querying.

- **Move collections** between divisions or teams in the same org; **query at org or
  division scope** to search many collections in one request; inherited **default tags**
  flow from ancestors to descendants (see [§8](#8-hierarchy-change-scenarios-structure--index-alignment)).

- **Hard wall only at org:** I never see another organization’s tree, libraries, or query
  results; APIs reject `scope_node_id` and `project_id` values outside the active org.

*Edge cases (orphans, validation, disk drift): [§11.4](#114-structure-workspace-integrity-and-disk-drift). Hierarchy moves: [§8](#8-hierarchy-change-scenarios-structure--index-alignment).*

---

## 3. Organization platform configuration

*Per-org RAG defaults — not shared across tenants.*

**As an organization admin, I want to:**

- Set default embedding model, reranker, and **one vector store path for the entire org**
  (`projects/_workspace/orgs/<org_id>/platform.design.yaml` → shared `vector_db` for all
  collections in that org).

- Save and **compile** platform design so defaults propagate to **collections under my org
  only** — compile must not touch another org’s libraries.

- Switch org in Platform builder via an org selector; loading/saving design always targets
  the selected org’s file.

*Edge cases (compile, embedding change): [§11.5](#115-platform-design-compile-and-defaults).*

---

## 4. Collection (library) builder

*One **pipeline config** per collection; one **vector index** per org (shared store).*

**As an org user, I want to:**

- Create a collection only under a parent node in **my active org** (division, team, or
  other valid parent).

- Configure ingest, chunk, retrieve, and generator blocks in Library builder for **that
  collection only** — using my org’s platform defaults as the baseline.

- Save/compile to `projects/<project_id>/kb.project.yaml` and `library.design.yaml` for
  **pipeline settings**; compiled manifest must reference the **org vector store**, not a
  private `projects/<id>/vector_db` per collection (target model).

- Ingest for that collection writes chunks into the **org DB** with metadata tying them to
  this collection and its place in the tree.

- Duplicate a collection **within the same org** as a starting point.

- Open Library builder only for collections that belong to my active org (and optionally
  filtered to the division/team I selected in structure).

*Edge cases (manifest, duplicate id, legacy paths): [§11.6](#116-collection-builder-manifests-and-pipeline-config).*

---

## 5. Ingesting documents

**As an org user, I want to:**

- Upload and ingest **into a collection**, persisting vectors in the **parent org’s single
  vector DB**; jobs are namespaced per `project_id` but target the same org store.

- Run ingest on collections in **different orgs at the same time** — each org’s vector DB is
  separate; no cross-org writes.

- Re-ingest a collection (or the whole org after embedding model change) with clear
  warnings; other orgs are untouched; sibling collections in the same org share the DB
  so re-index policy must be explicit (collection-only vs org-wide).

- Not start a second ingest on a collection while a structure **move** is pending if the
  implementation queues moves during ingest ([§8.10](#810-ingest-and-query-during-hierarchy-edits)).

*Edge cases: §11.7 below.*

---

## 6. Querying — hierarchical scope inside the org

*Cross-collection search **within** the org is a feature. Cross-**org** search is forbidden.*

**As an org user, I want to:**

| Scope | Searches (same org vector DB) |
|-------|--------------------------------|
| Organization | All chunks in the org store whose metadata matches any collection under the org root |
| Division | Chunks for collections under that division’s subtree |
| Team | Chunks for collections under that team’s subtree |
| Collection | Chunks tagged for that `collection_id` / `project_id` only |

- Run **search** or **generate** at any scope with **one retrieval pass** against the org
  index (metadata filters reflect the workspace tree), not N separate database connections
  per collection.

- Run **search** or **generate** at any scope; answers cite which **collection** each passage
  came from (metadata), even though physical storage is org-unified.

- Be **rejected** (clear error) if I pass a `scope_node_id` or `project_id` from another
  org — **no org crossover in query APIs.**

- Query collections that are cold-started on demand if not warmed, without failing the request.

**Org query API:** `POST /api/organizations/{org_id}/query` (search by default;
`generate: true` for a full answer) and `POST …/query/stream` for SSE generation.
Legacy `/search` and `/generate` routes remain aliases. Workspace scoped routes stay valid when
`scope_node_id` is validated against `org_id`. See [MULTI_ORG_PLATFORM.md](MULTI_ORG_PLATFORM.md).

*Edge cases (empty scope, stale tags, LLM down): [§11.8](#118-query-generate-and-scope).*

---

## 7. Start / stop — org and collection

**As a platform operator or org admin, I want to:**

- **Start org** → warm the **org vector store** (and org-scoped retrieval context) for fast
  query; optional: track which collections were recently used inside that org.

- **Stop org** → evict that org’s warmed store from memory.

- **Start / stop a single collection** may mean “enable/disable” or priority within the same
  org DB (product detail TBD); it must **not** imply a separate physical vector DB per collection.

- Keep other orgs running while I start/stop or edit structure in one org.

*Edge cases (restart, cache eviction, activate vs start): [§11.9](#119-runtime-memory-cache-and-api-process).*

---

## 8. Hierarchy change scenarios (structure ↔ index alignment)

When the operator reorganizes the org tree in the Dashboard or Platform builder, **documents
and embeddings are not re-uploaded** unless the user explicitly runs ingest again. The
platform must keep three layers consistent:

| Layer | Source of truth | What changes on reorganize |
|-------|-----------------|----------------------------|
| **Structure** | `workspace.yaml` (nodes, `parent_id`, `org_id`, `default_tags`) | Immediate on save |
| **Collection config** | `projects/<project_id>/kb.project.yaml`, `library.design.yaml` | Pipeline settings; optional sync of `corpus.tags` from inherited tags |
| **Index** | Org vector DB (target) | Chunk **metadata** updated to match current tree; embeddings unchanged |

**Invariant:** `project_id` (collection identity) does **not** change when the node moves in
the tree. Cross-org moves are **forbidden**.

### 8.1 Move collection (e.g. Team A → Division B)

**User action:** Drag or reparent a **collection** node under a different division, team, or
org root (same `org_id`).

| Updates immediately | Does not change |
|---------------------|-----------------|
| Node `parent_id`, `sort_order` | `project_id`, files under `projects/<project_id>/` |
| Collection node `default_tags` = merge of **new** ancestors’ `default_tags` | Chunk embeddings (target model) |
| Tree-based query scope (division / team / org fan-out uses **current** tree) | Physical org vector DB path |

| Updates required (target implementation) | Notes |
|------------------------------------------|-------|
| `kb.project.yaml` `corpus.tags` (optional sync) | Align with new inherited tags so **future** ingests match |
| Chunk metadata in org store | Set tree scope fields (`org_id`, `project_id`, ancestor node ids or tag keys) — **bulk update**, no re-embed |
| UI confirmation | “Structure updated. Scope follows new location. [Tags on existing chunks updated \| run Re-tag if you use team/division filters].” |

**Query behavior after move (same org):**

- **Tree scope** (`scope_node_id` = Division B, Team A, org root): correct **immediately**
  because scope is derived from `workspace.yaml` (list collections in subtree → filter chunks).
- **Explicit metadata filters** (e.g. Ask `filter_team=…`, corpus tag filters): correct only
  after chunk metadata sync or re-ingest; until then, flag collection as **metadata stale** in UI.

**Must not:** Create a new `projects/<id>/vector_db`, copy vectors, or require re-upload of source files.

### 8.2 Move division or team (subtree)

**User action:** Reparent a **division** or **team** node (and all descendants move with it).

| Behavior | Requirement |
|----------|-------------|
| All descendant collection nodes | Keep same `project_id`; `parent_id` chain updates implicitly |
| Descendant `default_tags` | Recompute for every **collection** under the moved subtree (walk new ancestors) |
| Chunk metadata | Bulk remap scope for **all** `project_id`s in the subtree (same rules as §8.1) |
| Validation | Cannot move org root; cannot attach subtree under a collection node unless schema allows; no cross-org parent |

### 8.3 Rename division, team, or collection (display only)

**User action:** Change `display_name` on a structure node.

| Updates | Index impact |
|---------|--------------|
| `workspace.yaml` node `display_name` | None required for retrieval |
| Collection node: sync `kb.project.yaml` `display_name` when node is a library | Optional metadata field `display_name` for citations — update if stored on chunks |

Renaming does **not** change `project_id`, node `id`, or query scope.

### 8.4 Edit `default_tags` on division or team

**User action:** Add or change tags on an ancestor (e.g. `team`, `business_unit`).

| Updates | Requirement |
|---------|-------------|
| Node’s own `default_tags` | Saved on that node |
| Descendant **collection** nodes | Recompute inherited tags (`_ancestor_tags` semantics) |
| Manifests | Optionally push merged tags into each affected collection’s `corpus.tags` |
| Existing chunks | Bulk metadata update OR mark affected collections “tags stale” until Re-tag / re-ingest |

Changing ancestor tags must **not** require moving the collection in the tree.

### 8.5 Add division or team

**User action:** Create a new non-collection node under org, division, or team.

| Impact | Requirement |
|--------|-------------|
| Structure only | No vector writes until a collection exists underneath |
| Query | New node appears in scope picker; empty subtree returns zero chunks until collections are added |

### 8.6 Delete division or team

**User action:** Remove a division or team node.

| Policy (product must pick one and document in UI) | Requirement |
|---------------------------------------------------|-------------|
| **Block** if subtree has collections | Default-safe: force user to move or delete collections first |
| **Cascade delete** | Explicit confirmation; deletes or unlinks all descendant collections per collection delete policy (§8.7) |
| **Re-parent children** | Optional: move child teams/collections to parent of deleted node before delete |

Deleting structure must **never** delete another org’s nodes or indexes.

### 8.7 Delete or unlink collection

**User action:** Remove a collection from the tree or delete the library entirely.

| Operation | Structure | Disk `projects/<project_id>/` | Org vector DB |
|-----------|-----------|--------------------------------|---------------|
| **Unlink from tree** | Remove node; optional keep disk project | Keep files | **Purge** chunks for that `project_id` OR leave orphaned chunks with tombstone policy (prefer purge) |
| **Delete library** | Remove node | Delete/archive project folder (confirmed) | Delete all chunks with `project_id` = that collection |

Unlinking must not remove sibling collections’ chunks from the org store.

### 8.8 Sync / attach unlinked library

**User action:** Link a disk project that belongs to this org into the tree under a chosen parent.

| Step | Requirement |
|------|-------------|
| Validate `org_id` | Project must not already belong to another org’s subtree |
| Create or update collection node | Set `project_id`, `parent_id`, inherited `default_tags` |
| Existing index | If chunks already exist (legacy per-project DB), migrate into org store with correct metadata; if empty, normal ingest |

### 8.9 Duplicate collection (within org)

**User action:** Copy pipeline config to a new `project_id` under a parent node.

| Result | Requirement |
|--------|-------------|
| New `project_id`, new tree node | New manifest files |
| Vectors | **Do not** copy embeddings in one step (out of scope §Out of scope); user ingests sources into new collection |
| Same org only | Forbidden to duplicate into another org’s tree in one action |

### 8.10 Ingest and query during hierarchy edits

| Situation | Requirement |
|-----------|-------------|
| Ingest running on collection A | Move of A should be **blocked** or **queued** until ingest completes (avoid half-old metadata) |
| Query during move | Allowed; scope uses tree state at request time; no cross-org leakage |
| Warm cache | Move does not require org stop/start; eviction policy unchanged |

### 8.11 Re-tag and re-ingest policies (operator tools)

When automatic bulk metadata update is not run on save, the product must offer:

| Action | When | Effect |
|--------|------|--------|
| **Re-tag** (target) | After move or ancestor tag change | Update chunk metadata from current tree + manifests; no re-embed |
| **Re-ingest collection** | User changed chunking/embedding or sources | Rebuild chunks for that `project_id` only in org DB |
| **Re-index org** | Org-wide embedding model change | Explicit warning; affects all collections in org |

Legacy installs with per-collection `vector_db` paths: moving in the tree updates scope via
project list immediately; tag filters may remain stale until per-collection re-ingest or migration to org store.

### 8.12 MCP and API after hierarchy change

- Tool definitions that accept `scope_node_id` or `project_id` must resolve against **current**
  `workspace.yaml` after any structure save.
- No MCP or HTTP call may return passages from a node outside the tool’s bound `org_id`.
- Connection snippets remain valid; scope labels should reflect updated `display_name`.

### 8.13 Live config changes (non-hierarchy)

**As an org user, I want to:**

- Change retrieval tuning, prompts, and LLM settings per collection with immediate effect on
  the next query (where implementation allows without restart).
- Reorganize per §8.1–§8.12 without re-uploading documents when only tree placement changes.

---

## 9. MCP integration (per organization)

*One shared MCP gateway serves many organizations; each tool call names the target `org_id`.*

**As an org user, I want to:**

- Connect agents to the **streamable HTTP** MCP gateway (`http://<host>:8081/mcp` in dev/Docker)
  with `X-API-Key` when `SMARTD_API_KEY` is set.

- Pass **`org_id` on every tool call** (e.g. `search_org_knowledge(org_id="acme", query="…")`)
  so results never mix organizations on the same gateway process.

- Or use **per-organization Cursor MCP entries** (exported from Dashboard or `GET /api/mcp/cursor-config`):
  each entry sets `X-Org-Id` so tools may omit `org_id`; explicit `org_id` on a call overrides the header.

- Use optional **`scope_node_id`** for division, team, or collection scope (same rules as HTTP org search).

- Get connection snippets from the org **Connection details** panel (HTTP URL, Cursor JSON named by `display_name`, sample tool call).

- Rely on the same isolation rules as HTTP APIs (org boundary + scope boundary).

**Transport:** Streamable HTTP only. Stdio MCP is not supported.

**Multi-org:** One MCP client may call different `org_id` values in the same session; no gateway restart required.

*Edge cases: [§11.10](#1110-mcp-and-external-agents). See [RETRIEVAL_PIPELINE.md](RETRIEVAL_PIPELINE.md) and [DOCKER.md](DOCKER.md).*

---

## 10. Observability

**As a platform operator or org user, I want to:**

- Dashboard health: API, models, and per-org run/warm status.

- Per-collection chunk counts and source lists, filtered by active org.

- Live logs for ingest and API operations.

- Optional retrieval audit trail per query scope.

*Edge cases (corruption, backup drift): [§11.12](#1112-failure-recovery-security-and-operations).*

---

## 11. Scenario catalog (what-if analysis)

Structured answers for **“What if…?”** questions that cut across sections. Use this during
design review, test planning, and acceptance — not only for hierarchy moves ([§8](#8-hierarchy-change-scenarios-structure--index-alignment)).

**Conventions**

| Column | Meaning |
|--------|---------|
| **What if** | Situation or operator mistake |
| **Required behavior** | Product must do this (target state unless noted “legacy”) |
| **Ref** | Related section |

### 11.1 Tenancy and cross-org isolation

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Query passes `org_id` for Org A but active UI context is Org B? | Resolve scope against **requested** `org_id` only after auth allows it; in phase 1 (single operator), validate `org_id` on every route and **reject** mismatched `scope_node_id` / `project_id` with 403/404 — never blend results | §6, checklist 3 |
| `scope_node_id` belongs to Org A but query targets Org B’s store? | **Reject** before retrieval; zero passages from Org A | §6 |
| MCP tool configured with Org A; caller passes Org B `project_id`? | Tool **rejects**; no fallback to active org | §9 |
| Operator copies a collection’s `project_id` into another org’s API call? | **Reject**; disk path alone must not bypass `org_id` on workspace node | §2 |
| Two orgs share the same embedding model on disk? | Allowed at infrastructure level; **indexes and queries remain isolated** per org path / metadata | Vector model |
| Platform operator searches “all orgs” from Ask? | **Forbidden** in phase 1 — one active org per query; no silent cross-org fan-out | Out of scope |

### 11.2 Active org, UI context, and navigation

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| User switches active org while Library builder is open on a collection from the previous org? | **Close or block** save until user confirms discard; reload builder for new org only — no save to wrong manifest | §1 |
| Active org has no collections yet? | Dashboard and structure editor work; Ask returns **empty result set** with clear message, not 500 | §6 |
| User bookmarks a URL with `project_id` from another org? | Page loads with **error or redirect** to active org; no data leak | §1 |
| Two browser tabs, different active orgs (same operator)? | Last-write-wins for active org is acceptable in phase 1; **document** that concurrent tabs can confuse context; APIs still enforce `org_id` per request | §1 |
| Org exists in structure but was never “opened” in UI? | Listed on Dashboard; **start** and query still work when `org_id` is explicit | §7 |

### 11.3 Organization lifecycle (create, delete, start, stop)

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Create org with duplicate `org_id`? | **Reject** at create with validation error | §1 |
| Delete org while ingest is running for a collection in that org? | **Cancel or block** delete until jobs finish or user confirms **force** (force = cancel jobs + delete) | §5, §1 |
| Delete org with `confirm: false`? | **No-op**; structure and vector DB unchanged | §1 |
| Start Org B while Org A is running? | Org B warms **without** stopping Org A | §7, checklist 5 |
| Stop Org A while a query is in flight for Org A? | Query **completes** or fails gracefully (no corrupt store); subsequent queries cold-load or report stopped | §7 |
| Start org with 50 collections and cache max = 3? | **Start succeeds**; `cache_warning: true`; LRU evicts within org; evicted collections cold-load on next query | §7, MULTI_ORG_PLATFORM |
| Activate org B (UI context) but only Org A is “started”? | Activation ≠ start; UI shows B; query may **cold-start** B’s store or prompt operator to start B | §1, §7 |
| `activate` API still stops previous org (legacy)? | **Target:** activation does **not** stop other running orgs; only changes UI/default context | §1 |
| Disk full during org create? | Create **rolls back** (no half-written `platform.design` or broken workspace slice) | §1 |
| Hard-delete org removes `projects/_workspace/orgs/<id>/`? | Removes org vector DB + platform design; **does not** delete unrelated `projects/<other_id>/` folders | §1 |

### 11.4 Structure, workspace integrity, and disk drift

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| `workspace.yaml` is invalid YAML or fails schema validation? | API **blocks** structure save; load returns issues list; running orgs keep last good snapshot or read-only mode (product choice — must not corrupt index) | §2 |
| Collection node references `project_id` with no folder on disk? | Node shows **unlinked** state; sync offers attach or remove node; query skips or errors per collection with clear message | §8.8 |
| Disk folder exists but no workspace node (orphan project)? | **Sync unlinked** lists it only under correct org adoption rules; never auto-assign to wrong org | §2, §8.8 |
| Same `project_id` linked under two orgs? | **Prevent** on sync — one org per `project_id` in workspace | §2 |
| Operator edits `workspace.yaml` by hand while UI is open? | Next load **reloads** file; UI warns if stale; no silent merge of conflicting edits | §2 |
| Move collection across orgs (drag to wrong org parent)? | **Reject** with validation error | §8, checklist 13 |
| Circular parent chain introduced? | **Reject** at save (`validate_move` / tree rules) | §8 |
| Org has zero divisions — only collections under root? | **Valid**; org-level scope includes all root collections | §2, §6 |

*Hierarchy-specific what-ifs (move, rename, delete, tags): see [§8](#8-hierarchy-change-scenarios-structure--index-alignment).*

### 11.5 Platform design, compile, and defaults

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Compile platform design for Org A while operator has Org B active? | Compile uses **explicit** `org_id` from request, not UI accident — only Org A manifests updated | §3 |
| Platform changes embedding model for the org? | **Warn** that all collections need re-index; do not auto-re-embed without confirmation | §3, §8.11 |
| Collection manifest overrides platform embedding path? | Collection override wins for **that** collection’s ingest/query; org store still shared | §4 |
| `platform.design` missing for an org? | **Create on org create** or lazy-init with defaults; builder never writes to global file for another org | §3 |
| Compile fails halfway (one collection invalid)? | **Report per-collection errors**; do not partially break other orgs’ manifests | §3 |

### 11.6 Collection builder, manifests, and pipeline config

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Create collection under wrong org parent (API tampering)? | Validate parent `org_id` matches collection node | §4 |
| Save library design while ingest is running? | **Allow** pipeline save; ingest uses manifest version at job start OR block with message (pick one, document) | §5 |
| Duplicate `project_id` on create? | **Reject** | §4 |
| User deletes `kb.project.yaml` on disk but node remains? | Operate shows **broken** state; repair = re-create manifest or unlink node | §4 |
| Collection uses legacy `index.path` → per-project `vector_db`? | Still works until migration; scoped search uses **tree + path**; migration path in §11.11 | Vector note |
| Hot-change reranker only in manifest? | Next query uses new reranker **without** re-ingest | §8.13 |

### 11.7 Ingest, documents, and sources

| What if | Required behavior | Ref |
|---------|-------------------|------|
| Ingest fails mid-batch (disk, parser, OOM)? | Job **failed**; per-file errors; siblings in batch isolated; other collections untouched | A |
| Same file uploaded twice (unchanged content)? | File-level skip; incremental chunk diff when content changes | A |
| Ingest to collection in stopped org? | **Allowed** on disk; query may cold-load — document choice | A |
| Parallel ingest two collections **same** org? | Same org DB; distinct `project_id`; no corruption | A |
| Parallel ingest two **orgs**? | Independent DB paths | A |
| Source file deleted from disk after ingest? | Chunks remain unless sweep opt-in | A |
| Empty upload (zero files)? | Job **completed**; zero new chunks; clear message | A |
| File too large / unsupported type? | Per-file error; others continue | A |
| User changes chunking then re-ingests? | Chunks for that source superseded via incremental diff | A |
| Operator cancels long ingest? | Job cancelled; lock released | C |
| BM25 after small additive ingest? | Incremental or documented full rebuild | B |

### 11.8 Query, generate, and scope

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Query org scope but org has no indexed chunks? | **200** with empty hits + message, not error | §6 |
| Query division scope with no collections underneath? | Empty result set | §6 |
| Query collection that was never ingested? | Empty or “no index” message; optional prompt to ingest | §6 |
| `scope_node_id` points to deleted node? | **404** with clear error | §6 |
| Metadata tag filter matches zero chunks (stale tags after move)? | Empty results; UI **stale tags** hint if structure changed ([§8.1](#81-move-collection-eg-team-a--division-b)) | §8 |
| LLM / generator unavailable? | Generate **fails** with actionable error; search-only path still returns passages if retrieval OK | §6 |
| Reranker model missing? | Degrade to vector-only or fail with message — **document** chosen behavior | §6 |
| Scoped search across 20 collections, 3 warmed? | **Single** org retrieval pass; cold collections loaded or skipped per policy — not 20 separate DB roots (target) | §6 |
| Generate at org scope cites wrong collection? | Citations include **`project_id` / collection name** from chunk metadata | §6 |
| Request rate exceeds capacity? | **429** or queue with backpressure; no cross-org impact | §10 |

### 11.9 Runtime, memory, cache, and API process

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| API process restarts while orgs were “started”? | **Stopped** in memory; disk indexes intact; operator restarts orgs from Dashboard | §7 |
| Evicted collection queried again? | **Cold load** succeeds; latency spike acceptable | §7 |
| Global `active_project` (legacy) disagrees with workspace scoped query? | Scoped routes **ignore** legacy active for fan-out; document for `/api/search` without scope | §6 |
| Operator runs bench ingest and product ingest concurrently? | Separate job namespaces; no overwrite of product jobs | MULTI_PROJECT_PLAN |
| Config hot-restart (exit code 3/4) during query? | In-flight request completes or fails cleanly; registry rehydrates from disk | §10 |

### 11.10 MCP and external agents

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| MCP tool called without `org_id`? | Tool **rejects** with clear error (no startup org binding) | §9 |
| Agent calls search with collection outside bound org? | Empty or error — **never** other org’s chunks | §9 |
| Structure changes while MCP session is long-lived? | Next tool call uses **current** `workspace.yaml` | §8.12 |
| Multiple MCP clients, same org, different scopes? | Supported; isolation by `org_id` + scope params | §9 |
| MCP and HTTP query same question simultaneously? | Both read same org store; no duplicate-write | §9 |

### 11.11 Migration, legacy installs, and mixed models

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Greenfield org after migration code ships? | **Only** org-level `vector_db`; new collections never create `projects/<id>/vector_db` | Checklist 16 |
| Legacy per-project DBs coexist with new org store? | Migration tool copies chunks + adds metadata; **read** path prefers org store when present | Vector note |
| Migrate Org A while Org B is live? | Migration **offline or per-org** job; no writes to Org B | §11.11 |
| Collection ingested before move to org store? | Post-migration Re-tag + validate scope filters | §8.11 |
| `workspace.yaml` v2 opened on new code? | **Auto-migrate** to v3 on load; backup or log migration | MULTI_ORG_PLATFORM |

### 11.12 Failure, recovery, security, and operations

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Chroma corruption for one org? | Org **start** fails with diagnostic; other orgs unaffected; operator can rebuild from sources | §10 |
| Partial delete — node removed but chunks remain? | **Avoid** (prefer purge on unlink §8.7); background **orphan scan** optional | §8.7 |
| Backup restores `workspace.yaml` but not vector DB? | Queries return empty/mismatch; UI shows **index out of sync** | §10 |
| Restore vector DB but old workspace tree? | Scope filters may not match tree; operator runs Re-tag or restore matching workspace | §8.11 |
| Secrets in `platform.design` committed to git? | **Out of scope** for product — document operator practice; env substitution where supported | §3 |
| Unauthenticated access to API (phase 1)? | **Assumed trusted network**; still enforce `org_id` in code for future RBAC | Delivery phasing |

### 11.13 Concurrent editing and race conditions

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Two operators edit same org structure simultaneously? | Last save wins **or** optimistic version conflict — must not produce invalid tree; show conflict error | §2 |
| Save structure during platform compile? | Both allowed if validations pass; compile does not delete nodes | §3 |
| Delete collection while query runs on that `project_id`? | Query completes on snapshot or **404** mid-flight — no crash | §8.7 |
| Re-ingest and query same collection concurrently? | **Serialize** per `project_id` or read consistent snapshot | §5, §8.10 |

### 11.14 Future phase (org portal, auth) — design now, build later

| What if | Required behavior (when built) | Ref |
|---------|--------------------------------|-----|
| Org admin logs in — only their org? | RBAC maps user → `org_id`; all APIs scoped | Delivery phasing |
| Platform operator vs org admin permissions? | Operator: all orgs; org admin: structure + collections, not delete other orgs | Delivery phasing |
| Org admin tries to edit `platform.design`? | Policy: allow or deny per role — **define before portal** | §3 |
| API key per org for MCP? | Key bound to single `org_id`; revocable | §9 |

*Not required for central-dashboard phase 1 except: **enforce `org_id` in code paths** as if auth existed.*

---

## Isolation checklist (acceptance)

Use this when reviewing an implementation pass:

**Org wall (must pass)**

1. **Central Dashboard** lists **all organizations**; drill-down shows **one active org** at a time.
2. Platform builder, compile, and `platform.design` never affect another org.
3. Scoped search/generate and project APIs **reject** nodes or `project_id`s from another org.
4. Moving or parenting nodes cannot cross `org_id` boundaries.
5. Starting Org B does **not** stop Org A unless the user explicitly stops Org A.

**Within org (must work — crossover allowed)**

6. All collections in an org share **one vector DB path**; chunks carry metadata for collection + tree scope.
7. Org / division / team / collection query scopes filter the **same** org index (structure-aware).
8. Moving a collection between divisions/teams updates **structure + metadata**, not a new Chroma folder per collection.
9. Full org tree visible in Platform builder for the active org.
10. After **move collection** (§8.1): tree-scoped query includes/excludes collection per **new** parent immediately; chunk metadata sync or explicit “stale tags” state documented in UI.
11. After **move division/team** (§8.2): all descendant collections get recomputed `default_tags`; bulk metadata remap (or Re-tag) covers every affected `project_id`.
12. **Delete collection** (§8.7): chunks for that `project_id` removed from org store (or documented orphan policy); other collections unchanged.
13. **Cross-org** reparent or sync: API returns clear error; no writes to other org’s vector DB.
14. **Ingest in progress**: move blocked or deferred; no partial metadata for same `project_id`.
15. **Rename / tag edit** (§8.3–§8.4): structure and manifests consistent; tag filters match chunks after Re-tag or auto bulk update.

**Storage migration (when leaving legacy)**

16. No new collection-only `projects/<id>/vector_db` paths for greenfield orgs; migrate existing per-project DBs into per-org store with metadata.
17. Post-migration, all §8 scenarios use org-unified storage rules only.

**Scenario catalog (sample — full list in [§11](#11-scenario-catalog-what-if-analysis))**

18. Cross-org query or MCP call with foreign `project_id` / `scope_node_id` → **rejected**, no passages.
19. Empty org / empty scope query → **200**, empty hits, clear message.
20. Org delete or collection delete during ingest → **blocked or force-confirmed**; no torn index.
21. Start Org B does not stop Org A; cache warning when collections > cap.
22. Invalid or hand-edited `workspace.yaml` → save **blocked**; no silent index corruption.
23. Orphan disk project / missing manifest → visible **unlinked** state; sync rules enforced.
24. Mid-ingest failure → job failed; sibling collections and other orgs unaffected.
25. API restart → in-memory warm state lost; disk data queryable after re-start.
26. Stale chunk tags after hierarchy change → tree scope correct; tag filters show stale hint or Re-tag.

---

## Out of scope (current version)

- **Per-organization product UI** (separate portal or login where an org admin manages only their tenant) — planned later; see [Delivery phasing](#delivery-phasing-who-uses-the-ui)
- Per-user authentication or RBAC (platform operator vs org admin)
- Subscription billing or usage metering
- Separate OS processes per organization (single API process is OK if isolation is enforced in code)
- Cloud vector backends (Qdrant, Pinecone, etc.)
- **Cross-organization** search, shared collections, or shared platform design files
- Copying indexed vectors from one org’s collection into another org’s collection in one step

---

## Related docs

- [RETRIEVAL_PIPELINE.md](RETRIEVAL_PIPELINE.md) — search/generate contract (statuses, hybrid, scoped search)
- [INGEST_PIPELINE.md](INGEST_PIPELINE.md) — ingest contract
- [MULTI_ORG_PLATFORM.md](MULTI_ORG_PLATFORM.md) — implementation notes and API table (may lag this requirements doc during build)
- [MULTI_PROJECT_RUNTIME.md](MULTI_PROJECT_RUNTIME.md) — per-collection warm runtime
- [MULTI_PROJECT_PLAN.md](MULTI_PROJECT_PLAN.md) — gap analysis and phased implementation (audit may lag requirements)
- [PRODUCT_VISION.md](PRODUCT_VISION.md) — long-term product narrative
