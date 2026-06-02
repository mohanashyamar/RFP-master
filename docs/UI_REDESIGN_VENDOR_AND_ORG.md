# Vendor Admin + Per-Org UI Redesign

**Scope:** Multi-tenant RaaS — vendor admin portal (`/admin/*`) and per-org tenant workspace (`/app/*`)  
**Ground truth:** Codebase as of 2026-06-02  
**Method:** Full read of all UI components, routes, API routes, and kernel before writing a single recommendation

## Implementation status (2026-06-02)

**Implemented** per verified master plan:

| Area | Done |
|------|------|
| API | `GET /api/organizations` — no Chroma `chunk_count`; adds `warm_mode`, `query_allowed`, `runtime_error` via `st.to_dict()` |
| API | `GET /api/environment/capabilities` — `manager_cache_max` |
| API | `GET /api/projects` — `indexed_chunks` on summary (manifest fingerprint) |
| Kernel | `OrgRegistry` runtime_error map; Warm 409 sets error; success clears |
| Kernel | `get_selected_embedding_model()` reads request snapshot |
| Vendor UI | Dual badges (`OrgStatusBadges`), Warm/Block/Unblock, overflow menu, no active-org section |
| Vendor UI | `VendorDeploymentSummary` — Queryable + Cache (not indexed chunks) |
| Tenant UI | `/app/home`, `/app/connection`, nav items, maintenance + connection on home |
| Entry | `/` → `/app/home`; vendors use `/admin` nav |
| Copy | `TenantOrgGate`, `ContextBar` cold terminology, onboarding uses `has_index` |

**Key new files:** `ui/src/components/OrgStatusBadges.jsx`, `ui/src/lib/org-status.js`, `ui/src/lib/org-maintenance.js`, `ui/src/pages/tenant/TenantHomePage.jsx`, `ui/src/pages/tenant/TenantConnectionPage.jsx`

---

## Table of Contents

1. [Current Architecture — What Exists](#1-current-architecture--what-exists)
2. [What Is Wrong and Why](#2-what-is-wrong-and-why)
3. [Vendor Admin UI — Redesign](#3-vendor-admin-ui--redesign)
4. [Per-Org Tenant UI — Redesign](#4-per-org-tenant-ui--redesign)
5. [What to Reuse vs Build vs Delete](#5-what-to-reuse-vs-build-vs-delete)
6. [Implementation Plan](#6-implementation-plan)

---

## 1. Current Architecture — What Exists

### Route map (from `ProductApp.jsx`)

```
VendorLayout  /admin/*
  /admin                   Dashboard vendorMode
                             └─ VendorDeploymentSummary   (API status, org count, running count, total chunks, LLM)
                             └─ StackUrlsCard             (infra URLs)
                             └─ HomeOnboardingChecklist
                             └─ OrganizationsPanel        (full org CRUD + warm/stop + retag + sync + structure summary)
  /admin/models            VendorModelCatalog
  /admin/platform          VendorPlatformSettings → Settings
  /admin/audit             AuditLogPanel
  /onboarding              OnboardingWizardPage

TenantLayout  /app/*
  /app/home                          TenantHomePage (NEW — org status, libraries, connection, maintenance)
  /app/connection                    TenantConnectionPage (NEW)
  /app/organization/structure        PlatformCanvas view=structure
  /app/organization/infrastructure   PlatformCanvas view=infra       (org defaults: creds, LLM, storage)
  /app/libraries                     LibrariesShell → LibrariesList
  /app/libraries/:id/documents       LibraryWorkspace → LibraryDocumentsPage  (upload + ingest)
  /app/libraries/:id/design          LibraryWorkspace → LibraryDesignPage     (pipeline config)
  /app/libraries/:id/connect         LibraryWorkspace → LibraryConnectTab     (test + MCP snippet)
  /app/documents                     TenantDocumentExplorer  (browse all indexed docs)
  /app/query                         QueryPage               (search + generate)
```

### Vendor nav (4 items)
`Tenants | Model catalog | Platform | Audit log`

### Tenant nav (6 items)
`Home | Organization | Libraries | Documents | Search | Connection`

### Key design fact from `ProductApp.jsx:65-81`

When the vendor clicks **Open** on an org, `handleOpenOrg` sets `activeOrgId` and navigates to `/app/organization/structure`. The vendor enters `TenantLayout`. **The same tenant workspace serves both the vendor inspecting a tenant and the tenant managing their own org.** This is correct and should be preserved.

---

## 2. What Is Wrong and Why

### 2a. Vendor admin shows tenant data — `chunk_count`

**`api/routes/organizations.py:71-82`** calls `org_chunk_stats(oid)` for every org on every `GET /api/organizations` request. Each call opens a Chroma client, iterates every project collection, and calls `collection.count()` per project. At 10 orgs × 4 libraries each = 40 Chroma queries on every dashboard page load.

The result feeds:
- `OrganizationsPanel.jsx:241` — per-org: `45,231 chunks`
- `VendorDeploymentSummary.jsx:34,62` — aggregated: **"Indexed chunks: 127,455"**

Chunk count is **tenant data volume**, not a platform metric. The vendor gains no operational signal from knowing how much content a tenant has indexed. This is analogous to a cloud provider showing the number of rows in each customer's database on their admin console.

### 2b. Three tenant operations are in the wrong place

These three operations in `OrganizationsPanel` require no vendor privilege — they operate on the active org's own data and workspace:

| Operation | Location today | Correct location |
|---|---|---|
| "Re-tag chunks" — rewrites Chroma metadata for active org | `OrganizationsPanel.jsx:330` | Tenant workspace |
| "Link disk libraries" — syncs disk projects into active org workspace | `OrganizationsPanel.jsx:321` | Tenant workspace |
| `OrgStructureSummary` — shows active org library/division counts | `OrganizationsPanel.jsx:339` | Tenant workspace |

### 2c. `OrgConnectionDetails` is vendor-only — tenants cannot reach it

The `OrgConnectionDetails` component (org-level API URL, MCP config, curl examples) is only accessible via the vendor admin panel. Tenants have no way to get their own org's connection details without asking the vendor to open the panel for them. The per-library `LibraryConnectTab` covers single-library MCP only, not org-scope search.

### 2d. Start = Activate coupling

`OrganizationsPanel.jsx:62-63`:
```jsx
const handleStartOrg = async (orgId) => {
    await setActiveOrgId(orgId)      // switches vendor console focus to this org
    await startOrganization(orgId)   // preloads memory (correct)
}
```
Clicking **Start** on Org B silently switches the vendor's console context to Org B. Warm = infrastructure operation. It must not change focus.

### 2e. Binary Running/Stopped badge is semantically wrong

`ProjectStatusBadge` knows four states: `running | stopped | loading | error`.

`stopped` conflates three distinct situations:
- **Cold** — indexed on disk, not in LRU memory, still queryable (normal)
- **Blocked** — operator explicitly stopped queries (billing/maintenance)
- **Error** — dimension mismatch or start failure

A Cold org is not a stopped org. Showing "Stopped" for Cold misleads both vendor and tenant.

### 2f. No tenant home page

`ProductApp.jsx:54` redirects root to `/admin`. Tenants landed at `/app/organization/structure` (the ReactFlow canvas) with no orientation, no org status, no connection details. There is no `/app/home` or equivalent.

### 2g. `TenantOrgGate` sends tenants to vendor admin

`TenantOrgGate.jsx:24` — when no org exists, the error tells the user to go to **Admin home** to create a tenant. In a SaaS deployment, tenants cannot create their own org. Wrong copy, wrong link.

---

## 3. Vendor Admin UI — Redesign

### 3a. VendorDeploymentSummary — replace "Indexed chunks"

**Remove:** `SummaryMetric label="Indexed chunks"` (tenant data aggregate, Chroma query storm)

**Replace with platform signals:**

```
┌────────────────────────────────────────────────────────────────┐
│  API          Tenants    Queryable      Cache         LLM      │
│  Reachable    4          3 of 4         5/8 slots     Configured│
│  ● ok         neutral    ● ok           ● warn        ● ok     │
└────────────────────────────────────────────────────────────────┘
```

| Metric | Source | Why it belongs here |
|---|---|---|
| API | `/api/health` | Platform is up |
| Tenants | `organizations.length` | How many customers |
| Queryable | orgs where `!is_org_stopped` | SLA signal — can customers get answers? |
| Cache | sum of `warmed_count` / `MANAGER_CACHE_MAX` | Platform resource budget utilization |
| LLM | `config.LLM_PROVIDER` set | Shared infra readiness |

**Cache slots** is the right framing for warm state at vendor level — it's a resource budget signal, not tenant data.

Also **remove `chunk_count` from `GET /api/organizations`** — the Chroma query per org disappears entirely. Chunk stats remain available at `GET /api/organizations/{id}/stats` for whoever needs them.

### 3b. OrganizationsPanel — per-org row

**Remove from every row:**
- `{org.chunk_count.toLocaleString()} chunks` — tenant data
- `{org.warmed_count}/{org.total_collections} libraries warm` — fraction reveals tenant's internal library count

**Add two semantic badges per row (replace single `ProjectStatusBadge`):**

**Badge 1 — Query Gate** (can the tenant's API calls succeed?):

| State | Condition | Color |
|---|---|---|
| `Queryable` | `!is_org_stopped` | green |
| `Blocked` | `is_org_stopped = true` | red |
| `Error` | dim mismatch or start failure | amber |

**Badge 2 — Warm State** (how much platform memory is this tenant consuming?):

| State | Condition | Color |
|---|---|---|
| `Warm` | `warm_mode == "full"` | green |
| `Partial` | `warm_mode == "partial"` | amber |
| `Cold` | `warmed_count == 0`, not blocked | gray |

Cache warning stays as a small indicator — it means this tenant's collection count exceeds `MANAGER_CACHE_MAX`.

**Revised per-row layout:**

```
┌───────────────────────────────────────────────────────────────────────┐
│  Acme Corp          [Queryable]  [Cold]   ⚠ cache                    │
│                                           [Open]  [Warm]  [···]      │
├───────────────────────────────────────────────────────────────────────┤
│  GlobalBank Ltd     [Queryable]  [Warm]                               │
│                                           [Open]  [Block] [···]      │
├───────────────────────────────────────────────────────────────────────┤
│  FinTech Startup    [Blocked]    [—]                                  │
│                                           [Open]  [Unblock] [···]    │
├───────────────────────────────────────────────────────────────────────┤
│  Legacy Corp        [Error]      [—]      dim mismatch                │
│                                           [Open]  [···]              │
└───────────────────────────────────────────────────────────────────────┘
```

**`···` overflow menu** per row:
- Rename
- Connection details (inline expand — reuses `OrgConnectionDetails`)
- Delete (with confirm)

### 3c. Actions — rename and decouple

| Current | Proposed | Change |
|---|---|---|
| `Open` | `Open` | Only action that activates org (sets console focus). Keep. |
| `Start` | `Warm` | Rename. **Remove `setActiveOrgId` from handler.** |
| `Stop` | `Block` | Rename to signal billing/maintenance intent. |
| `Connection` | Move to `···` menu | Declutter primary row. |
| `Rename` | Move to `···` menu | Declutter primary row. |
| `Delete` | Move to `···` menu | Declutter primary row. |

**One-line fix in `OrganizationsPanel.jsx`:**
```jsx
// REMOVE this line from handleStartOrg:
await setActiveOrgId(orgId)
```

### 3d. Remove the "Active organization" section entirely

The expanded block below the org list currently shows `OrgStructureSummary`, "Re-tag chunks", "Link disk libraries", and `OrgConnectionDetails` for the active org. Every one of these belongs in the tenant workspace. The vendor uses **Open** to enter the tenant workspace when they need to inspect or operate on a tenant.

Remove the entire block (`OrganizationsPanel.jsx:313-347`).

### 3e. API change — remove `chunk_count` from org list

`api/routes/organizations.py` — remove lines 71-74 and the `chunk_count` key from the response dict. Also add `query_allowed: bool` to `OrgRuntimeStatus.to_dict()`:

```python
# org_registry.py — add to OrgRuntimeStatus.to_dict()
"query_allowed": not self._is_org_stopped_check(self.org_id),
```

The frontend derives `queryable_count` from `org.query_allowed` without any extra API calls.

### 3f. Vendor admin final structure

```
VendorNav: Tenants | Model catalog | Platform | Audit log

/admin
  ┌── Platform Health Strip ──────────────────────────────────┐
  │  API: ok  │  Tenants: 4  │  Queryable: 3/4  │  Cache: 5/8  │  LLM: ok  │
  └───────────────────────────────────────────────────────────┘
  ┌── Stack URLs (collapsible) ────────────────────────────────┐
  └───────────────────────────────────────────────────────────┘
  ┌── Tenant Roster ───────────────────────────────────────────┐
  │  [+ New tenant]                    [Copy Cursor MCP all]   │
  │  Acme Corp        [Queryable][Cold] ⚠  [Open][Warm][···]   │
  │  GlobalBank       [Queryable][Warm]    [Open][Block][···]  │
  │  FinTech Ltd      [Blocked][—]         [Open][Unblock][···]│
  └───────────────────────────────────────────────────────────┘

/admin/models       Model catalog (embedding, rerank, chat tabs)  — unchanged
/admin/platform     Platform settings                             — unchanged
/admin/audit        Audit log                                     — unchanged
```

---

## 4. Per-Org Tenant UI — Redesign

### 4a. The fundamental insight

The entire `TenantLayout + /app/*` **is already the per-org UI.** Every page is org-scoped via `activeOrgId`. The entire pipeline — structure editing, library management, ingest, search, document explorer — exists and works.

What's missing:
1. A home/landing page
2. Org-level connection details accessible to the tenant
3. The three operations displaced into vendor admin

### 4b. Add `/app/home` — Tenant Home Page

One new file, ~120 lines, zero new API calls, assembled from existing components.

**Layout:**

```
┌────────────────────────────────────────────────────────────┐
│  Acme Corp                                                 │
│  [Queryable]  [Cold — first query loads your index]        │
├────────────────────────────────────────────────────────────┤
│  LIBRARIES                                                 │
│  ┌──────────┬──────────┬──────────┬──────────────────────┐ │
│  │ Legal KB │ HR Docs  │ RFP Arch │      + New library   │ │
│  │ [Warm]   │ [Cold]   │ [Warm]   │                      │ │
│  │ 312 docs │ 80 docs  │ 1.2k docs│                      │ │
│  │ [Open →] │ [Open →] │ [Open →] │                      │ │
│  └──────────┴──────────┴──────────┴──────────────────────┘ │
├────────────────────────────────────────────────────────────┤
│  CONNECTION DETAILS                       [Copy all ↓]    │
│  ▸ OrgConnectionDetails (collapsed by default)            │
├────────────────────────────────────────────────────────────┤
│  MAINTENANCE                                               │
│  [Link disk libraries]   [Re-tag chunks]                  │
└────────────────────────────────────────────────────────────┘
```

**Component reuse — zero new API calls:**

| Element | Reused from | Hook / data source |
|---|---|---|
| Org name + warm badge | `ProjectStatusBadge`, `orgWarmLabel` | `useOrg()` — already live |
| Library cards (name, warm, doc count) | `listProjects` + `structureData.nodes` | Already fetched in QueryPage and TenantLayout |
| Connection details | `OrgConnectionDetails` | Already complete, just imported |
| Warm status badge | `ProjectStatusBadge` | Already exists |
| Re-tag + Sync handlers | Lifted from `OrganizationsPanel` | Same API calls from `org-api.js` |

**Route:** `ProductApp.jsx` — add `/app/home` route under `TenantLayout`. Change current root redirect from `/admin` to `/app/home` for tenant entry, or add a dedicated entry-point logic based on role.

### 4c. Add `/app/connection` — Tenant Connection Page

Tenants currently have no way to get their org-level connection details (search across all libraries, org-scoped MCP) without the vendor opening the admin panel for them. The per-library `LibraryConnectTab` covers single-library MCP only.

Entire file:

```jsx
// pages/tenant/TenantConnectionPage.jsx — ~20 lines
export const TenantConnectionPage = () => {
  const { activeOrgId, organizations } = useOrg()
  const activeOrg = organizations.find(o => o.id === activeOrgId)
  return (
    <div className="max-w-2xl space-y-4">
      <h2 className="text-lg font-semibold text-slate-900">
        Connect your AI assistant
      </h2>
      <p className="text-sm text-slate-600">
        API endpoints and MCP configuration for {activeOrg?.display_name}.
        Use these to connect Cursor, Claude Desktop, or any MCP client to your
        entire knowledge base.
      </p>
      <OrgConnectionDetails
        orgId={activeOrgId}
        orgDisplayName={activeOrg?.display_name}
        organizations={organizations}
        defaultOpen
      />
    </div>
  )
}
```

Zero new logic. One import of an existing component.

### 4d. TenantNav — add Home and Connection

```
Current:   Organization | Libraries | Documents | Search
Proposed:  Home | Organization | Libraries | Documents | Search | Connection
```

`Home` → `/app/home`  
`Connection` → `/app/connection`

The "Connection" nav item surfaces what previously required a vendor admin to hand-deliver.

### 4e. Move the three displaced operations to Tenant Home

Remove from `OrganizationsPanel` (vendor admin). Add to `TenantHomePage` Maintenance section.

```jsx
// handlers lifted verbatim — same API calls, same logic
const handleRetag = async () => { ... }    // POST /api/organizations/{id}/retag
const handleSync  = async () => { ... }    // POST /api/workspace/structure/sync
```

No API changes. No new logic. Cut-paste.

### 4f. Warm status — visible to tenant, no Start/Stop buttons

On the tenant home page, the org warm state is shown read-only. Tenants need to know if their org is Cold (first query will be slower) because it directly affects their experience.

The vendor-only actions (Warm/Block/Delete) do not appear in the tenant workspace. If your SaaS model allows tenants to self-warm (trigger preload), the existing `POST /api/organizations/{id}/start` endpoint already enforces `assert_caller_may_access_org` — a scoped key works. This is a product policy decision, not a code gate.

### 4g. Fix TenantOrgGate

```jsx
// CURRENT — wrong in SaaS context:
<Link to={VENDOR_ROUTES.home}>Admin home</Link>

// PROPOSED:
<p>Contact your administrator to provision your organization.</p>
```

### 4h. Tenant workspace final structure

```
TenantNav: Home | Organization | Libraries | Documents | Search | Connection

/app/home
  ┌── Org status ─────────────────────────────────────────────┐
  │  Acme Corp  [Queryable]  [Cold]                           │
  └───────────────────────────────────────────────────────────┘
  ┌── Libraries ───────────────────────────────────────────────┐
  │  [Legal KB · Warm · 312] [HR Docs · Cold · 80] [+ New]   │
  └───────────────────────────────────────────────────────────┘
  ┌── Connection details (OrgConnectionDetails) ───────────────┐
  └───────────────────────────────────────────────────────────┘
  ┌── Maintenance ─────────────────────────────────────────────┐
  │  [Link disk libraries]    [Re-tag chunks]                 │
  └───────────────────────────────────────────────────────────┘

/app/organization/structure      PlatformCanvas structure    — unchanged
/app/organization/infrastructure PlatformCanvas infra        — unchanged
/app/libraries                   LibrariesList               — unchanged
/app/libraries/:id/documents     LibraryDocumentsPage        — unchanged
/app/libraries/:id/design        LibraryDesignPage           — unchanged
/app/libraries/:id/connect       LibraryConnectTab           — unchanged
/app/documents                   TenantDocumentExplorer      — unchanged
/app/query                       QueryPage                   — unchanged
/app/connection                  TenantConnectionPage        — NEW (20 lines)
```

---

## 5. What to Reuse vs Build vs Delete

### Reuse verbatim (zero changes)

| Component | Currently at | Reused in |
|---|---|---|
| `OrgConnectionDetails` | vendor admin only | Tenant home + `/app/connection` |
| `ProjectStatusBadge` | vendor admin rows | Tenant home org status bar |
| `orgWarmLabel` function | `OrganizationsPanel` | Tenant home — lift to shared util |
| `retagOrganization` API call | `OrganizationsPanel` | Tenant home Maintenance section |
| `syncOrgProjects` API call | `OrganizationsPanel` | Tenant home Maintenance section |
| `TenantDocumentExplorer` | `/app/documents` | Unchanged |
| `QueryPage` | `/app/query` | Unchanged |
| `PlatformCanvas` | `/app/organization/*` | Unchanged |
| `LibraryWorkspace` and tabs | `/app/libraries/*` | Unchanged |
| `StackUrlsCard` | vendor admin | Unchanged in vendor admin |

### Build new (small surface)

| File | Lines | What it does |
|---|---|---|
| `pages/tenant/TenantHomePage.jsx` | ~120 | Org status + library cards + connection + maintenance |
| `pages/tenant/TenantConnectionPage.jsx` | ~20 | Wraps `OrgConnectionDetails` for tenant |
| Updated `TenantNav.jsx` | +2 routes | Home + Connection nav items |
| Updated `ProductApp.jsx` | +2 route entries | Register new pages |

### Delete / remove

| What | Where | Why |
|---|---|---|
| `chunk_count` from `org_chunk_stats` call | `organizations.py:71-74` | Chroma query storm + tenant data in vendor view |
| `chunk_count` display | `OrganizationsPanel.jsx:241` | Tenant data |
| `warmed_count/total_collections` text | `OrganizationsPanel.jsx:239` | Replaced by warm state badge |
| `"Indexed chunks"` metric | `VendorDeploymentSummary.jsx:62` | Tenant aggregate data |
| `OrgStructureSummary` block | `OrganizationsPanel.jsx:339` | Tenant workspace internals |
| "Re-tag chunks" button | `OrganizationsPanel.jsx:330` | Moves to tenant home |
| "Link disk libraries" button | `OrganizationsPanel.jsx:321` | Moves to tenant home |
| `"Active organization"` section | `OrganizationsPanel.jsx:313-347` | Entire block — tenant workspace |
| `setActiveOrgId(orgId)` in `handleStartOrg` | `OrganizationsPanel.jsx:62` | Warm ≠ Activate |
| `VENDOR_ROUTES.home` link | `TenantOrgGate.jsx:24` | Wrong target in SaaS context |

---

## 6. Implementation Plan

Ordered by dependency and blast radius. Each step is independently testable.

### Step 1 — API: remove chunk_count from org list (backend)

**File:** `api/routes/organizations.py`

Remove the `org_chunk_stats` call and `chunk_count` key from `list_organizations_api`. Add `query_allowed` to the response:

```python
# Remove lines 71-74 (chunk_stats call and exception handler)
# Remove "chunk_count": chunks["chunk_count"] from statuses.append(...)

# Add to OrgRuntimeStatus (org_registry.py):
"query_allowed": not self.org_id in self._stopped_orgs,
```

**Verify:** `GET /api/organizations` no longer triggers Chroma queries. Response has `query_allowed` per org.

---

### Step 2 — Vendor: decouple Start from Activate

**File:** `ui/src/pages/dashboard/OrganizationsPanel.jsx:62`

```jsx
// REMOVE this one line:
await setActiveOrgId(orgId)
```

**Verify:** Clicking Warm on Org B does not switch the org selector or nav context to Org B.

---

### Step 3 — Vendor: replace Running/Stopped with two badges

**Files:** New `OrgStatusBadges.jsx` component + update `OrganizationsPanel.jsx`

```jsx
// OrgStatusBadges.jsx
export const QueryGateBadge = ({ queryAllowed, errorState }) => { ... }
export const WarmStateBadge = ({ warmMode }) => { ... }

// States:
// QueryGateBadge: Queryable (green) | Blocked (red) | Error (amber)
// WarmStateBadge: Warm (green) | Partial (amber) | Cold (gray)
```

Replace `<ProjectStatusBadge status={warmLabel} />` and the "partial warm" span.

**Verify:** Cold org shows gray "Cold" badge without showing "Stopped". Blocked org shows red "Blocked" query gate.

---

### Step 4 — Vendor: remove displaced operations from OrganizationsPanel

**File:** `ui/src/pages/dashboard/OrganizationsPanel.jsx`

Delete:
- The "Active organization" section block (lines ~313-347)
- `chunk_count` render (line ~241)
- `warmed_count/total_collections` text (line ~239)

Move `orgWarmLabel` to a shared util (`lib/org-status.js`) — it will be needed by tenant home too.

**Verify:** Vendor admin org list renders without chunk counts, without structure summary, without retag/sync buttons.

---

### Step 5 — Vendor: update VendorDeploymentSummary

**File:** `ui/src/pages/dashboard/VendorDeploymentSummary.jsx`

Replace:
```jsx
// Remove:
const totalChunks = organizations.reduce(...)
<SummaryMetric label="Indexed chunks" value={chunksLabel} />

// Add:
const queryableCount = organizations.filter(o => o.query_allowed).length
const totalWarmSlots = organizations.reduce((s, o) => s + (o.warmed_count ?? 0), 0)
<SummaryMetric label="Queryable" value={`${queryableCount} of ${orgCount}`} ... />
<SummaryMetric label="Cache" value={`${totalWarmSlots}/${MANAGER_CACHE_MAX} slots`} ... />
```

**Verify:** No Chroma data in vendor summary. Warm cache utilization visible.

---

### Step 6 — Tenant: add TenantHomePage

**File:** `ui/src/pages/tenant/TenantHomePage.jsx` (new, ~120 lines)

Assembles existing components:
- Org status row from `useOrg()` + warm badge
- Library cards from `listProjects(activeOrgId)` + `structureData.nodes`
- `OrgConnectionDetails` for the active org
- Retag + Sync handlers (lifted from OrganizationsPanel, same API calls)

**No new API calls.**

---

### Step 7 — Tenant: add TenantConnectionPage

**File:** `ui/src/pages/tenant/TenantConnectionPage.jsx` (new, ~20 lines)

Wraps `OrgConnectionDetails` with a page title and descriptive copy.

---

### Step 8 — Wire new pages into router and nav

**File:** `ui/src/product/ProductApp.jsx`
```jsx
// Add under TenantLayout:
<Route path="/app/home" element={wrap(<TenantHomePage />)} />
<Route path="/app/connection" element={wrap(<TenantConnectionPage />)} />
// Change root redirect:
<Route path="/" element={<Navigate to="/app/home" replace />} />
```

**File:** `ui/src/components/navigation/nav-routes.js`
```js
export const TENANT_ROUTES = {
  home: '/app/home',          // add
  connection: '/app/connection', // add
  // ... existing routes unchanged
}
```

**File:** `ui/src/components/navigation/TenantNav.jsx`
```jsx
// Add two NavLinks:
<NavLink to={TENANT_ROUTES.home}>Home</NavLink>
// ... existing items ...
<NavLink to={TENANT_ROUTES.connection}>Connection</NavLink>
```

---

### Step 9 — Fix TenantOrgGate copy

**File:** `ui/src/product/TenantOrgGate.jsx:24`
```jsx
// Replace vendor link with neutral message:
<p className="mt-1 text-amber-800">
  Contact your administrator to provision your organization.
</p>
```

---

### Step 10 — Vendor: move overflow actions to `···` menu

**File:** `ui/src/pages/dashboard/OrganizationsPanel.jsx`

Move Connection, Rename, Delete into a `···` dropdown per row. Primary row shows only: `[Open]  [Warm / Block / Unblock]  [···]`.

---

### Summary of what changes vs what stays

| | Vendor admin | Tenant workspace |
|---|---|---|
| **Unchanged** | VendorNav (4 items), Model catalog, Platform settings, Audit log, StackUrlsCard | All existing pages: Organization canvas, Libraries, Documents, Search |
| **Modified** | VendorDeploymentSummary (metrics), OrganizationsPanel (badges, actions, remove displaced ops) | TenantNav (+2 items), TenantOrgGate (copy fix) |
| **Added** | OrgStatusBadges component | TenantHomePage, TenantConnectionPage |
| **Removed** | chunk_count display, active org section, retag/sync/structure summary | — |
| **Moved** | retag, sync operations → tenant home | Receives retag, sync from vendor panel |

---

*Generated 2026-06-02. Code is the source of truth — verify all file paths and line numbers before implementing.*