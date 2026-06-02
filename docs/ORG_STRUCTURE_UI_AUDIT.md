# Organization Structure UI Audit

**Route:** `#/app/organization/structure`  
**Component rendered:** `PlatformCanvas view="structure"` (ReactFlow canvas + node side panel)  
**Date:** 2026-06-02

---

## Summary

| Category | Issue Count |
|---|---|
| Critical | 2 |
| High | 9 |
| Medium | 10 |
| Low / Accessibility | 8 |
| **Total** | **29** |

---

## Analysis 1 — General UI, Logic, and Code Issues

### Critical

**1. Backspace/Delete fires while typing in rename inputs**

`PlatformCanvas.jsx:311–320` — A global `keydown` listener fires on any Delete or Backspace when a canvas node is `selectedNodeId`, with no guard for active input focus. Steps to reproduce: click a node to select it, then click into the node's rename field in the side panel and press Backspace. The delete confirmation dialog opens while the user is editing text. No mitigation (e.g., `document.activeElement instanceof HTMLInputElement` check) is applied.

---

### High

**2. Error state shows an empty canvas instead of an error screen**

`PlatformCanvas.jsx:462–468` — Only `structureLoading` triggers an early return. When `structureError` is set, the canvas renders with no nodes (empty graph) and shows only a small inline banner. The user sees a blank canvas and has no idea why.

**3. Organization selector renders when only 1 org exists**

`PlatformCanvas.jsx:473` — Condition is `organizations.length > 0`. With a single org the dropdown shows one unchangeable item. Should be `organizations.length > 1`.

**4. `infraError` is shown twice on the Infrastructure tab**

`PlatformCanvas.jsx:493–497` and `PlatformCanvas.jsx:554–556` — The shared top banner shows `infraError || structureError`. Then inside `showInfrastructure`, there is a second identical error paragraph. Infrastructure errors render twice on screen.

**5. `mutationBusy` excludes `moveNode` and `updateNode`**

`PlatformCanvas.jsx:308`:
```js
const mutationBusy = mutations.createNode.isPending || mutations.deleteNode.isPending
```
`moveNode.isPending` and `updateNode.isPending` are not tracked. The Delete key interlock at line 313 (`!mutationBusy`) can trigger during a pending rename or reparent.

**6. `globalThis.confirm()` used for irreversible operations**

`PlatformCanvas.jsx:369` (Reset org defaults) and `PlatformCanvas.jsx:412` (Delete credential) — Native browser confirm dialogs are synchronous, unstyled, cannot be keyboard-navigated consistently across browsers, and are sometimes suppressed by browser settings. Both actions are destructive and warrant a proper in-app modal.

**7. Drag-reparent failure gives no feedback to the user**

`PlatformCanvas.jsx:294–305` — When `findReparentTarget` returns `null` (invalid drop target), the node snaps back silently. Compare with `onConnect` at line 243 which shows `toast.error('Invalid hierarchy connection…')`. The silent failure makes the user think the canvas is broken.

**8. `onReconnect` edge drop on empty canvas gives no feedback**

`PlatformCanvas.jsx:252–264` — When a user drags an edge endpoint and releases over empty canvas space, `newConnection.target` is `null`, triggering the early return. ReactFlow snaps the edge back with no toast or message. The user cannot tell if the operation was aborted or silently succeeded.

---

### Medium

**9. Tree indentation only applies to label text, not the drag handle**

`StructureTree.jsx:95–98` — `paddingLeft: ${row.depth * 12}px` is applied only to the `<span>` containing the display name. The `⠿` drag handle and type emoji icon are siblings at column 0 for all depth levels. Deeply nested nodes look misaligned — the handle floats left while text is indented.

**10. `<output>` element used for general status text**

`StructureNodePanel.jsx:74` — The HTML `<output>` element is a form control for calculation results (e.g., a calculator). Using it for collection index status text is semantically incorrect; screen readers announce its role as a form output widget.

**11. DeleteNodeDialog cascade description wrong for leaf nodes**

`DeleteNodeDialog.jsx:58–63` — When `hasChildren` is `false`, the cascade button's description reads *"Removes child nodes; archives collection libraries."* but there are no children. Should read something like *"Archives documents and removes the collection."*

**12. Canvas height is a magic number**

`PlatformCanvas.jsx:500` — `height: calc(100vh - 9rem)` hardcodes the height of all chrome above the canvas. If the `SetupGuideStrip`, error banner, or org selector changes height, the canvas overflows or clips.

**13. Canvas node selection not preserved across tab switches**

`selectedNodeId` is local state in `PlatformCanvas`. Switching to the Infrastructure tab and back destroys the component and resets selection to `null`.

**14. `findNodePath` rebuilds `nodesById` internally**

`structure-utils.js:4–12` — The function accepts `nodes[]` and calls `buildNodesById` internally, even though every caller already holds `nodesById`. A minor per-breadcrumb performance waste that also duplicates the function signature unnecessarily.

**15. `nodesById` memoized on a derived string key**

`PlatformCanvas.jsx:139`:
```js
const nodesById = useMemo(() => buildNodesById(flatNodes), [structureLayoutKey])
```
`structureLayoutKey` is a JSON string derived from `flatNodes`. Memoizing on a derived value instead of the source array is unusual and can mask future bugs if the key derivation ever misses a field.

---

### Low / Accessibility

**16. `role="treeitem"` missing required ARIA attributes**

`StructureTree.jsx:69` — The ARIA spec requires `aria-level`, `aria-setsize`, and `aria-posinset` on each `treeitem`. Without them, screen readers announce a flat list with no hierarchy information.

**17. Keyboard conflict between drag handle and row selection**

`StructureTree.jsx:80–88` — The drag handle is a `<button>` inside a keyboard-focusable `div`. When focus is on the drag button and the user presses Enter, the outer `div`'s `onKeyDown` fires for selection in addition to the button's default behavior, double-firing the select action.

**18. Undo is permanently wired as dead code**

`StructureEditorPanel.jsx:202–203` — `canUndo={false}` and `onUndo={() => {}}` are hardcoded constants. The Undo button never appears. Either implement it or remove the prop from `StructureToolbar`'s interface.

**19. Empty canvas has no "add node" affordance**

When a fresh org has only the root organization node, the canvas is mostly blank. The `SetupGuideStrip` at the top guides the user, but there is no in-canvas CTA (overlay prompt, pulsing button, or guided tooltip) attached to the org node itself.

**20. Validation issue banners have no dismiss action**

`StructureEditorPanel.jsx:175–189` — Structure issue warnings from the API render as a read-only list. There is no per-issue dismiss button and no way to acknowledge or suppress them.

---

## Analysis 2 — Edge / Connection Interaction Issues

### Critical

**21. Delete key on a selected edge does nothing**

`PlatformCanvas.jsx:532` sets `deleteKeyCode={null}`, disabling ReactFlow's built-in keyboard deletion for **both nodes and edges**. The custom `keydown` handler at lines 311–320 only checks `selectedNodeId` (a node ID), never a selected edge ID. Result: selecting an edge and pressing Delete or Backspace is a no-op.

---

### High

**22. Edge click target is 1.5 px wide — unreliable to select**

`HierarchyEdge.jsx:39–46` — Edge `strokeWidth` is 1.5 (unselected) or 2 (selected). Both endpoint circles use `pointer-events: none`. The only hittable area is the thin SVG path. Users frequently miss it and click the canvas pane instead, which deselects everything before the `×` button appears.

**23. `edgesReconnectable` steals clicks from edge selection**

`PlatformCanvas.jsx:525` passes `edgesReconnectable` to ReactFlow. In ReactFlow v12, `edgesReconnectable` registers invisible drag zones near edge endpoints. Clicking near an edge end initiates a reconnect drag instead of edge selection, making it nearly impossible to reliably select an edge to get the `×` delete button.

**24. Edge `×` button reparents to org root instead of truly deleting**

`HierarchyEdge.jsx:29–35`:
```js
childNode.data?.callbacks?.onReparent?.(target, orgNode.id)
```
"Deleting" an edge moves the child node to be a direct child of the organization root — it does not remove the relationship. If the child is already a direct child of the org root, this fires a redundant `moveNode` API call. The button title reads *"Move child under organization"* but users see only `×` and expect deletion.

**25. No busy state during edge `×` button click**

`PlatformCanvas.jsx:308` — `moveNode.isPending` is not included in `mutationBusy`. After clicking the `×` button, the edge stays interactive during the API call. A second click fires a duplicate `moveNode` request.

---

### Medium

**26. Vestigial `db-in` handle on OrgNode misleads users**

`OrgNode.jsx:42`:
```jsx
<Handle type="target" position={Position.Left} id="db-in" ... />
```
This blue handle is a leftover from a previous database infrastructure canvas layer. It now serves no purpose. Users see a blue dot on the left of the org node and attempt to draw connections into it, which may produce unexpected or rejected reparenting results.

**27. Handle positions are inconsistent across node types**

`DivisionNode.jsx:60` uses `!left-0.5` (2 px offset). `CollectionNode.jsx:58` uses `!left-1` (4 px). `TeamNode.jsx:42` has no offset. Edge endpoints land at visually different positions per node type, producing misaligned edge terminations when comparing connections between different node types.

---

### Low

**28. `onReconnect` drops on empty canvas have no feedback**

Covered in issue 8 (Analysis 1). Repeated here for completeness in the edge interaction context.

**29. `edgesReconnectable` drag with no target silently resets the edge**

When an edge endpoint is dragged and released over empty canvas, ReactFlow snaps the edge back to its original position with no message. The user cannot tell if the drag was cancelled intentionally or if something went wrong.

---

## Analysis 3 — Free Tree Creation (Hierarchy Flexibility)

The intended parent-child rules are:
- Org → Division ✓
- Org → Team ✓
- Org → Collection ✓
- Division → Team ✓
- Division → Collection ✓
- Team → Collection ✓
- Collection → Collection (sub-collections) ✓

### Root Cause: Two Backend Modes, No UI Toggle

#### Fixed Mode (Default)

`schema.py:28–35` defines the strict default hierarchy:

```python
_CHILD_TYPES = {
    None:             {organization},
    organization:     {division},        # ← org can ONLY parent divisions
    division:         {team},            # ← division can ONLY parent teams
    team:             {collection},      # ← team can ONLY parent collections
    collection:       {collection},      # ← sub-collections only
}
```

**In fixed mode, the following intended relationships are BLOCKED:**
- Org → Team: ❌
- Org → Collection: ❌
- Division → Collection: ❌

Fixed mode is the default for every new workspace with no `structure_schema` in the YAML manifest.

#### Flexible Mode

`structure_rules.py:37–50` — Flexible mode activates when `manifest.structure_schema` contains a `library_types` field. In flexible mode with default node types:

```
org         → any grouping type (division, team) OR any library type (collection) ✓
division    → any grouping type OR any library type ✓
team        → any grouping type OR any library type ✓
collection  → library types only (collection) ✓
```

Flexible mode DOES support all the intended relationships — but:

**There is no UI control to enable flexible mode.** Enabling it requires manually editing `workspace.yaml` (or a `kb.project.yaml`) to add a `structure_schema.library_types` block. No setting exists in the Organization Structure page, Infrastructure tab, or anywhere in the product UI.

---

### Free Tree Issues (Frontend)

**FT-1 (High): OrgNode hardcodes `+ Team` and `+ Collection` buttons that fail in fixed mode**

`OrgNode.jsx:84–103` — The quick-add buttons on the organization node are hardcoded:

```jsx
<button onClick={() => data.callbacks.onAddChild(data.id, 'division')}>+ Division</button>
<button onClick={() => data.callbacks.onAddChild(data.id, 'team')}>+ Team</button>
<button onClick={() => data.callbacks.onAddChild(data.id, 'collection')}>+ Collection</button>
```

These are NOT filtered by the `structureRules` from the API. In fixed mode (the default), clicking `+ Team` or `+ Collection` on the org node sends a create request that the backend rejects with HTTP 400. The user sees only a toast error after the full API round-trip. The button should be hidden or disabled when the operation is invalid.

**FT-2 (High): DivisionNode hardcodes `+ Collection` which fails in fixed mode**

`DivisionNode.jsx:105–111` — The `+ Collection` button on division nodes is hardcoded. In fixed mode, `division → collection` is not allowed (only `division → team`). Clicking it produces a backend 400 error.

**FT-3 (High): Canvas node inline buttons bypass all `structureRules` validation**

The `structureRules` from the API are used in `StructureToolbar` (inside `StructureEditorPanel`) but `StructureEditorPanel` is NOT rendered on the `#/app/organization/structure` route. The main canvas uses `PlatformCanvas` where all node add buttons (`onAddChild`) go directly to `createNode.mutateAsync` with no client-side rule check. Rule enforcement is entirely deferred to the backend 400 response.

**FT-4 (Medium): `DEFAULT_ADD_OPTIONS` fallback in `structure-rules-utils.js` is wrong for fixed mode**

`structure-rules-utils.js:2–10`:
```js
export const DEFAULT_ADD_OPTIONS = [
  { type: 'division', parent_types: ['organization'] },
  { type: 'team',     parent_types: ['organization', 'division'] },  // org→team invalid in fixed mode
  { type: 'collection', parent_types: ['organization', 'division', 'team', 'collection'] },
  //                                    ↑org→collection and division→collection both invalid in fixed mode
]
```

This fallback is used when `structureRules` is `undefined` (before the API response arrives, or in `StructureEditorPanel` compact mode). It shows toolbar buttons and permits drag-drop for combinations that the backend will reject in fixed mode.

**FT-5 (Medium): `canDropOnParent` fallback allows invalid drag-reparents in fixed mode**

`structure-rules-utils.js:28–35` — When `rules` is not yet loaded, `canDropOnParent` falls back to `DEFAULT_ADD_OPTIONS`. This means the canvas visually accepts drag-reparent operations (e.g., dragging a collection onto a division) that the backend immediately rejects. The node snaps to the target visually, the mutation fires, the backend returns 400, and the canvas stays in the optimistic position until the query invalidation triggers a re-render.

**FT-6 (Medium): TeamNode has no add buttons for grouping types in flexible mode**

`TeamNode.jsx` only shows `+ Collection`. In flexible mode, teams can parent divisions and other teams. The button set is not generated from `structureRules` and has no code path to show these options.

**FT-7 (Medium): `add_node` backend does not pre-validate placement type — full round-trip on invalid requests**

`operations.py:169–212` — `add_node` appends the new node to the in-memory manifest and runs the full `validate_workspace` sweep. If the placement is invalid, it raises `ValueError` (HTTP 400) without saving. This is safe but means that every invalid add (caused by hardcoded canvas buttons) incurs a full server-side validation cycle before returning the error.

**FT-8 (Low): No UI indicator that the workspace is in fixed vs. flexible mode**

Users have no way to tell which mode is active from the UI. The `structure.rules.flexible` field is returned by the API (`build_structure_rules` line 95) but is never surfaced to the user in any component. Users who want the intended flexible hierarchy have no in-product path to enable it.

**FT-9 (Low): CollectionNode source handle implies collections can parent non-collections**

`CollectionNode.jsx:59` — Every node has a `<Handle type="source">` on the right, allowing users to drag-draw connections FROM a collection to any other node type. In both fixed and flexible modes, collections can only parent other collections. The source handle on collections creates a false affordance — the visual suggests any outgoing connection is valid, but the `onConnect` handler will reject most of them.

---

## Issue Index (All 29 Issues)

| # | Category | Severity | Description | File |
|---|---|---|---|---|
| 1 | Logic | Critical | Delete/Backspace fires delete dialog while typing in rename input | `PlatformCanvas.jsx:311–320` |
| 2 | UI | High | `structureError` shows empty canvas, not error screen | `PlatformCanvas.jsx:462–468` |
| 3 | UI | High | Org selector visible with only 1 org | `PlatformCanvas.jsx:473` |
| 4 | UI | High | `infraError` displayed twice on Infrastructure tab | `PlatformCanvas.jsx:493,554` |
| 5 | Logic | High | `mutationBusy` misses `moveNode` and `updateNode` | `PlatformCanvas.jsx:308` |
| 6 | UX | High | `globalThis.confirm()` used for destructive actions | `PlatformCanvas.jsx:369,412` |
| 7 | UX | High | Drag-reparent failure is silent — no rejection toast | `PlatformCanvas.jsx:294–305` |
| 8 | UX | High | Edge reconnect drop on empty canvas gives no feedback | `PlatformCanvas.jsx:252–264` |
| 9 | UI | Medium | Tree indent applies to label only, not drag handle | `StructureTree.jsx:95–98` |
| 10 | Code | Medium | `<output>` element misused for index status text | `StructureNodePanel.jsx:74` |
| 11 | UX | Medium | Cascade delete description wrong for leaf nodes | `DeleteNodeDialog.jsx:58–63` |
| 12 | UI | Medium | Canvas height is a magic number `calc(100vh - 9rem)` | `PlatformCanvas.jsx:500` |
| 13 | UX | Medium | Node selection lost on tab switch | `PlatformCanvas.jsx` (local state) |
| 14 | Code | Medium | `findNodePath` rebuilds `nodesById` internally | `structure-utils.js:4–12` |
| 15 | Code | Low | `nodesById` memoized on derived string key | `PlatformCanvas.jsx:139` |
| 16 | A11y | Low | `role="treeitem"` missing `aria-level`/`aria-setsize`/`aria-posinset` | `StructureTree.jsx:69` |
| 17 | A11y | Low | Drag handle button conflicts with row keyboard selection | `StructureTree.jsx:80–88` |
| 18 | Code | Low | Undo wired as permanent dead code | `StructureEditorPanel.jsx:202–203` |
| 19 | UX | Low | Empty canvas has no in-canvas "add node" affordance | `PlatformCanvas.jsx` |
| 20 | UX | Low | Validation issue banners cannot be dismissed | `StructureEditorPanel.jsx:175–189` |
| 21 | Interaction | Critical | Delete key on selected edge does nothing | `PlatformCanvas.jsx:311–320,532` |
| 22 | Interaction | High | Edge click target is 1.5 px — too small to reliably select | `HierarchyEdge.jsx:39–46` |
| 23 | Interaction | High | `edgesReconnectable` intercepts clicks, preventing edge selection | `PlatformCanvas.jsx:525` |
| 24 | Interaction | High | Edge `×` reparents to org root instead of detaching | `HierarchyEdge.jsx:29–35` |
| 25 | Interaction | Medium | No busy state while edge `×` API call is in-flight | `PlatformCanvas.jsx:308` |
| 26 | UI | Medium | Vestigial `db-in` handle on OrgNode misleads users | `OrgNode.jsx:42` |
| 27 | UI | Low | Handle offsets inconsistent across node types | `DivisionNode/TeamNode/CollectionNode` |
| FT-1 | Free Tree | High | OrgNode hardcodes `+ Team`/`+ Collection` — fail in fixed mode | `OrgNode.jsx:84–103` |
| FT-2 | Free Tree | High | DivisionNode hardcodes `+ Collection` — fails in fixed mode | `DivisionNode.jsx:105–111` |
| FT-3 | Free Tree | High | Canvas inline add buttons bypass `structureRules` entirely | `OrgNode/DivisionNode/TeamNode` |
| FT-4 | Free Tree | Medium | `DEFAULT_ADD_OPTIONS` fallback is wrong for fixed mode | `structure-rules-utils.js:2–10` |
| FT-5 | Free Tree | Medium | `canDropOnParent` fallback allows invalid drag-reparents | `structure-rules-utils.js:28–35` |
| FT-6 | Free Tree | Medium | `TeamNode` missing grouping-type add buttons for flexible mode | `TeamNode.jsx` |
| FT-7 | Free Tree | Medium | Backend validates add post-insert — full round-trip on rejected adds | `operations.py:169–212` |
| FT-8 | Free Tree | Low | No UI indicator of fixed vs. flexible hierarchy mode | `PlatformCanvas.jsx` / no component |
| FT-9 | Free Tree | Low | Collection source handle implies it can parent any node type | `CollectionNode.jsx:59` |

---

## Recommended Fix Priority

### Fix First (Blocking UX)
1. **Issue 21** — Wire edge deletion into the custom `keydown` handler.
2. **Issue 1** — Guard the `keydown` handler against active `<input>` / `<textarea>` focus.
3. **Issue 22 + 23** — Widen the edge hit area (use `BaseEdge interactionWidth`) and disable or limit `edgesReconnectable` to avoid competing with selection.
4. **FT-1 + FT-2 + FT-3** — Filter OrgNode/DivisionNode/TeamNode add buttons through the loaded `structureRules`, disabling invalid combinations.

### Fix Next (High Noise)
5. **Issue 2** — Add an error early-return alongside the loading early-return.
6. **Issue 3** — Change `organizations.length > 0` to `organizations.length > 1`.
7. **Issue 4** — Remove the duplicate `infraError` block inside `showInfrastructure`.
8. **Issue 5** — Add `moveNode.isPending` and `updateNode.isPending` to `mutationBusy`.
9. **Issue 6** — Replace both `globalThis.confirm()` calls with a proper in-app confirmation modal.
10. **Issue 24** — Clarify edge `×` semantics; show what the action will do (reparent to root) in the tooltip/button label.

### Fix Later (Quality / A11y)
- Issues 9, 10, 11, 12, 13 — UI polish and copy corrections.
- Issues 16, 17 — ARIA compliance.
- FT-4, FT-5 — Fix fallback `DEFAULT_ADD_OPTIONS` to match flexible hierarchy.
- FT-8 — Read-only flexible hierarchy indicator (no fixed-mode toggle).

---

## Remediation status (2026-06-02)

All indexed issues (1–29, FT-1–FT-9) were addressed in code unless noted below.

| Area | Status |
|------|--------|
| Keyboard / edge interaction (1, 21–25) | Fixed — input focus guard, edge detach via Delete, wider hit area, `edgesReconnectable={false}`, busy state |
| Canvas UX (2–8) | Fixed — error screen, org selector threshold, confirm modals, drag/reconnect toasts |
| Flexible hierarchy (FT, backend) | Fixed — flexible-only validation, scoped API responses, rule-driven add buttons, early `add_node` check |
| Polish / a11y (9–20, 26–27) | Fixed — tree indent, semantics, selection persistence, handle cleanup |
| Analysis 3 “fixed default” | **Doc correction** — loader injects flexible schema; product is flexible-only |

**Out of scope (unchanged):** full undo stack (18 — dead props removed); renaming retrieval preset id `strict` (label-only clarification).