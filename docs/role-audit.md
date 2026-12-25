# Nexus RAG Platform role audit

Walked signed-out visitors, trial users, members, organization administrators, and platform administrators against the local stack. Each confirmed issue was reproduced in the browser or through the API, then fixed on this branch.

Member document upload and library Start/Stop stay available. Ingest mutations use project write access, and a write-capable member is allowed to change library content. Trial sessions remain read-only.

## Counts

| Severity | Confirmed and fixed |
|---|---|
| High | 6 |
| Medium | 9 |
| Low | 4 |

## Confirmed findings

### R1 — Member could save a library pipeline

- **Role:** Member
- **Page / flow:** Library Pipeline, `PUT /api/builder/libraries/{id}/design`
- **Issue:** Design writes used project membership, so a member reached validation instead of being refused.
- **Severity:** High
- **Reproduce:** Sign in as a member and `PUT` a library design. Before the fix the response was 422. After the fix it is 403. `GET` design stays 200.
- **Fix:** Design writes, reset, snapshot, compile, apply, prompt save, template assign, and prompt-override clear now require `require_project_admin_in_org`. Reads stay on `require_project_reader_in_org`.

### R2 — Trial connection details created a personal MCP key

- **Role:** Trial visitor
- **Page / flow:** Assistants & API, connection details
- **Issue:** Opening connection details created a personal MCP key and returned the secret.
- **Severity:** High
- **Reproduce:** Start Try the demo, open Assistants & API, expand connection details. Before the fix a key secret was present. After the fix the page shows the demo note and no key id or secret.
- **Fix:** Trial principals skip personal key creation in `api/services/org_connection.py`.

### R3 — Member could list organization audit events

- **Role:** Member
- **Page / flow:** `GET /api/organizations/{org}/audit-events`
- **Issue:** The route allowed any organization reader.
- **Severity:** High
- **Reproduce:** Call the route as a member. Before the fix the response was 200. After the fix it is 403.
- **Fix:** The route now requires organization settings admin.

### R4 — Builder credential metadata was visible to any signed-in user

- **Role:** Member, trial visitor
- **Page / flow:** `GET /api/builder/credentials`
- **Issue:** Any authenticated caller could list credential labels and providers.
- **Severity:** High
- **Reproduce:** Call the route as a member. Before the fix the response was 200. After the fix it is 403. An organization administrator still receives 200.
- **Fix:** The route now requires a platform administrator or an organization administrator. The organization canvas and generator panel skip the credential list unless the caller is an organization administrator.

### R5 — Library pipeline page crashed for members

- **Role:** Member, trial visitor
- **Page / flow:** `/app/orgs/{org}/libraries/{id}/design`
- **Issue:** The canvas referenced `templateDropActive` while the state is `templateDragActive`, then a keyboard effect used `handleFitView` before it was declared. The page went blank.
- **Severity:** High
- **Reproduce:** Sign in as a member and open Pipeline. Before the fix the page was blank and the console showed `ReferenceError`. After the fix the canvas renders.
- **Fix:** Correct the drag-state name, move the keyboard effect below `handleFitView`, and wrap the library documents and design routes in an error boundary.

### R6 — Session bootstrap signed the user out on HTTP 429

- **Role:** Any signed-in role
- **Page / flow:** App load, `/api/auth/me` and refresh
- **Issue:** A rate-limit response during session restore cleared the session and sent the user to sign-in.
- **Severity:** High
- **Reproduce:** Return 429 from the session bootstrap calls. Before the fix the UI treated the user as signed out. After the fix it retries, keeps the stored session, and shows Try again.
- **Fix:** Auth bootstrap retries 429 responses and holds the session instead of signing out.

### R7 — Member and trial pipeline still offered write controls

- **Role:** Member, trial visitor
- **Page / flow:** Library Pipeline, generator inspector, prompt templates
- **Issue:** Save was hidden, but generator fields, template editing, palette drag, snapshot restore, and Test prompt could still change local or server prompt state. Test prompt saved prompts before generating.
- **Severity:** Medium
- **Reproduce:** Sign in as a member, open Pipeline, select Generator, and open a prompt template. Before the fix those fields were editable. After the fix they are disabled, Save/Reset/New template stay hidden, and Test prompt does not save. An organization administrator still sees Save, Reset, and New template, and can edit generator fields.
- **Fix:** Pipeline read-only mode follows `canManageStructure`. Generator writes, template editing, palette drag, history restore, and prompt save on test are limited to structure administrators.

### R8 — Trial library documents still showed upload and indexing

- **Role:** Trial visitor
- **Page / flow:** Demo library Documents
- **Issue:** The read-only trial could see Start, upload, Index now, rebuild, and remove.
- **Severity:** Medium
- **Reproduce:** Start the demo and open the sample library documents. After the fix those controls are hidden and the heading is “Documents indexed in this library.”
- **Fix:** Document and runtime write controls follow `canWrite`, which is false for trial sessions.

### R9 — Organization audit page omitted events

- **Role:** Organization administrator
- **Page / flow:** Admin → Audit
- **Issue:** The page showed retention only. Recent audit events were not listed.
- **Severity:** Medium
- **Reproduce:** Sign in as an organization administrator and open Audit. After the fix Recent audit events is listed.
- **Fix:** Add `OrgAuditEventsPanel` and load `/api/organizations/{org}/audit-events`.

### R10 — Platform audit table showed dashes

- **Role:** Platform administrator
- **Page / flow:** `/admin/audit`
- **Issue:** Postgres retrieval rows use `event_time` and `metadata`. The table expects `ts`, `tool`, `status`, `result_count`, `top_score`, `query_sha256_16`, and `sources`.
- **Severity:** Medium
- **Reproduce:** Open the platform audit log after a search. Before the fix the tool and status cells were dashes. After the fix the row shows the tool, status, result count, and sources.
- **Fix:** Map Postgres retrieval rows onto the table fields in `GET /api/logs/audit`.

### R11 — Unknown organization URL redirected without saying why

- **Role:** Member, organization administrator
- **Page / flow:** `/app/orgs/{unknown}/home`
- **Issue:** The app silently sent the user to another organization.
- **Severity:** Medium
- **Reproduce:** Open `/app/orgs/does-not-exist/home` while signed in. After the fix the page says the organization is not available and links to an organization the user belongs to.
- **Fix:** `TenantOrgRoute` shows a refusal instead of redirecting.

### R12 — Duplicate library and structure edits were offered to non-structure roles

- **Role:** Member, trial visitor
- **Page / flow:** Libraries list, library workspace, organization canvas
- **Issue:** Duplicate library and canvas add actions were visible without structure-admin rights.
- **Severity:** Medium
- **Reproduce:** Sign in as a member and open Libraries and a library workspace. After the fix Duplicate library and canvas add actions are hidden.
- **Fix:** Those controls follow `canManageStructure`. Canvas layout skips add options when structure is read-only.

### R13 — Guided setup showed the IT manifest to users who cannot manage settings

- **Role:** Member
- **Page / flow:** Guided setup
- **Issue:** Show IT manifest was available without settings-admin rights.
- **Severity:** Medium
- **Reproduce:** Open Guided setup as a user who cannot manage settings. After the fix the IT manifest panel is omitted.
- **Fix:** Render `ItManifestPanel` only when `canManageSettings` is true. The sidebar IT entry uses the same check.

### R14 — Invitation preview used the organization id

- **Role:** Invitee
- **Page / flow:** `/invite/accept`
- **Issue:** The invitation named the organization by id, and the password field did not state the minimum length.
- **Severity:** Low
- **Reproduce:** Open a valid invitation link. After the fix the page uses the organization display name and says to use at least 8 characters.
- **Fix:** Invitation preview and accept include `org_display_name`. The accept form shows the password hint.

### R15 — Audit retention showed “undefined days”

- **Role:** Organization administrator
- **Page / flow:** Admin → Audit
- **Issue:** Missing retention values rendered as `undefined days`.
- **Severity:** Low
- **Reproduce:** Open Audit when the organization uses the platform default. After the fix the page shows the platform default and does not print `undefined days`.
- **Fix:** Render a dash when a day count is missing, and say when the organization uses the platform default.

### R16 — Trial MCP key panel offered create and rotate

- **Role:** Trial visitor
- **Page / flow:** Assistants & API, My MCP keys
- **Issue:** The trial panel offered key creation even though the session is read-only.
- **Severity:** Medium
- **Reproduce:** Start the demo and open Assistants & API. After the fix Create key and rotate copy are absent.
- **Fix:** `MyMcpKeysPanel` is read-only for trial users.

### R17 — Member pipeline inspector override selects stayed enabled

- **Role:** Member, trial visitor
- **Page / flow:** Library Pipeline inspector
- **Issue:** Embedding and rerank override selects stayed enabled while the rest of the inspector was busy or read-only.
- **Severity:** Low
- **Reproduce:** Open Pipeline as a member and inspect Search. After the fix the override selects are disabled.
- **Fix:** Pass `busy={busy || readOnly}` into the inspector.

### R18 — Unknown signed-out URL was a blank page

- **Role:** Signed-out visitor
- **Page / flow:** `/this-page-does-not-exist`
- **Issue:** An unknown URL rendered a blank page. This was already fixed in `82d1c59` and rechecked during this audit.
- **Severity:** Low
- **Reproduce:** Open `/this-page-does-not-exist`. The page shows Page not found.
- **Fix:** Already on this branch before the role-audit commits. Rechecked after the role fixes.

### R19 — Signed-out health and config errors named settings

- **Role:** Signed-out visitor
- **Page / flow:** `GET /api/health`, `GET /api/config`
- **Issue:** Production auth failures named internal settings. This was already fixed in `82d1c59` and rechecked.
- **Severity:** Medium
- **Reproduce:** In production mode, call those routes with no credentials. The response is 401 `Authentication required.` with no `SMARTD_` names.
- **Fix:** Already on this branch before the role-audit commits. Rechecked after the role fixes.

## Residual items

- A write-capable member can still upload, index, start, and stop a library they can write. That matches the ingest write check.
- A newly created personal MCP key can take up to `API_KEY_CACHE_TTL_SECONDS` (default 30) to appear in the MCP gateway process. After that window, a member key initialized MCP for `org-a` and was refused for `org-b`.
- Live Google, Microsoft, GitHub, Apple, organization SSO, and MFA still need the owner’s provider and policy configuration.
- The live host stays on the previous deploy until someone rebuilds and rolls the images. This audit did not deploy and did not merge PR #1.

## Checks

- Targeted backend tests for design writes, credentials, audit events, trial connection details, and Postgres audit mapping passed.
- Browser recheck at 1440 px covered member documents and pipeline, organization administrator pipeline and audit, trial documents, pipeline, and connection details, platform audit, unknown organization, and the signed-out unknown URL.
- Member pipeline generator fields and prompt template fields were disabled. Organization administrator generator fields and Save stayed available.
