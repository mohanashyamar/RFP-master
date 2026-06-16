# AI Behavior Studio — Design Specification

**What this document is:** A complete, reviewed design for making AI behavior fully configurable
from the UI — no file editing, no code changes, no SSH access required.

**Who this is for:** Engineering team implementing the feature. Product team reviewing scope.

**Implementation plan:** [`.cursor/plans/ai_behavior_studio_plan_00fecb7e.plan.md`](../.cursor/plans/ai_behavior_studio_plan_00fecb7e.plan.md) — codebase verification, phase sequencing, and open decisions.

---

## Executive Summary

Today, how the AI behaves — what tone it uses, what it focuses on, what instructions it follows
when answering from your documents — is hardcoded in files on the server. An org admin cannot
change it. A project owner can partially change the Chat behavior, but not the MCP (Cursor/Claude
Desktop) behavior. And there is no concept of "this document type needs different handling than
that document type."

This design fixes all three gaps with a single coherent system, delivered in 6 phases.

**The analogy that explains it:** Think of how you already manage LLM models and vector
databases — you pick them from a dropdown, configure them per org or per project, and save.
AI behavior (prompts and instructions) needs exactly the same treatment. Right now it does not
have it.

---

## Part 1 — Veteran's Review of the Plan

### What the Plan Gets Right

**1. The data model follows the established org-config pattern.**
`org_prompt_config` uses the same **API, service, and route pattern** as `org_retrieval_config`
(migration 026) — org-scoped CRUD, Postgres gate, `TenantHomePage` panel placement. Table shape
differs intentionally: typed TEXT columns with DB `CHECK` constraints (preamble length, rerank
length) rather than JSONB `values`. Predictable for the team; stronger validation at the DB layer.

**2. The three-tier cascade (Platform → Org → Project) is architecturally sound.**
`first_nonempty()` semantics — project beats org beats platform — is the correct inheritance
model. It matches how every enterprise configuration system works (think: group policy, Helm
values, Kubernetes ConfigMap overlays). Empty string means "inherit from parent," not "use empty
string." That distinction must be enforced consistently throughout the implementation.

**3. Collection preambles are the right abstraction at the right layer.**
Injecting collection-specific interpretation cues into the XML context block — not into the system
prompt — is the correct approach. Instructions are **co-located with their documents** inside
`<document_collection type="…"><reading_instructions>…</reading_instructions><documents>…</documents></document_collection>`
so the model reads constraints while consuming content (not from a distant preamble block).
This keeps the system prompt generic while domain logic attaches to the document type.

**4. The UI placement is correct.**
Adding both new panels to `TenantHomePage.jsx` alongside existing org settings panels
(`OrgRetrievalConfigPanel`, `OrgSecurityPanel`, etc.) is the right call. No new routes, no new
navigation items, no new mental model for the user. It fits naturally into "org settings."

**5. The template isolation fix (Phase 6) is correctly identified as a security issue, not a
feature.**
Cross-org template visibility is a real multi-tenant isolation breach. It is right to call it out
separately. It should not be deferred past Phase 3.

---

### What the Plan Gets Wrong or Misses

**Problem 1 — The UI speaks to engineers, not admins.**

The current plan uses terms like `corpus_type`, `answer_system`, `user_template`, `surface`,
`mcp_instructions`, `rerank_instruction`. These are internal code field names. A non-technical
org admin does not know what a `corpus_type` is. They do not know what "surface" means in this
context. They do not know what a reranker instruction does.

The UI must use plain language. This is not cosmetic — it determines whether the feature gets
used or ignored after launch.

**Problem 2 — "Collection" is an engineering concept. The user thinks in terms of
"document types" or "knowledge areas."**

An org admin at a pharma company does not think "I need to configure corpus_type=clinical_trial."
They think "I want the AI to read Clinical Trial documents differently than it reads Safety Data
Sheets." The UI must let them name their document types in their own language and map them to
what the system calls a collection. The `corpus_type` field value should be a technical identifier
that the admin sets once and forgets — the label is what they interact with daily.

**Problem 3 — No concept of a "Behavior Profile" as a named, reusable entity at org level.**

Today, templates are the reusable unit — but they only cover Chat. The plan adds `mcp_instructions`
and `surface` to templates, which is good. But the plan does not address the fact that an org may
want a named, saveable "behavior profile" that bundles together: a system prompt, a user template,
MCP instructions, a context profile, AND a set of collection preambles — and applies the whole
bundle to a project in one action.

Without this, an org admin who wants to apply the same AI behavior across 10 projects must
configure each project individually. That is not enterprise-grade. The template concept needs
to be elevated to cover the full configuration surface, not just the two prompt text fields it
covers today.

**Problem 4 — Phase 6 (template registry isolation) is too late.**

The current template registry is a workspace-wide singleton with no org_id scoping. Any
authenticated user from any org can list and read every custom template. This is not a "future
nice-to-have" — it is a data isolation breach that exists today. It must be fixed in Phase 1 or
Phase 2, not Phase 6.

**Problem 5 — The `extraction_template` field in `org_collection_prompts` is premature.**

The plan includes `extraction_template TEXT NOT NULL DEFAULT ''` in the `org_collection_prompts`
table for a future two-stage generation mode. This is speculative. It adds a field to a DB table
and a UI form for a capability that has no implementation plan and no verified user need. Per the
project guidelines: no abstractions for single-use code, no features beyond what was asked.
Remove it from Phase 4. Add it only when two-stage generation is designed and scoped.

**Problem 6 — The `surface` toggle (Chat / MCP / Both) on collection prompts adds complexity
with marginal value.**

An org admin creating a collection prompt for "RFP Pricing" does not naturally think "I want this
to apply to Chat but not MCP." They want consistent AI behavior across both surfaces. Introducing
a per-collection surface toggle means:
- The UI must explain what Chat vs. MCP means to a non-technical user
- The logic for "which preambles apply to this request" becomes a conditional join
- There are now 3× as many combinations to test

Start with `surface = 'both'` always. Add per-surface overrides only if a customer explicitly
requests it. Remove the toggle from the initial UI.

**Problem 7 — No live preview of what the AI will actually do.**

The plan defines what gets configured but not how the admin verifies the configuration is correct
before it affects real users. An org admin writing a collection preamble has no way to see what
the final context block will look like when it reaches the AI. No way to run a test query and see
the answer.

This is the single most common cause of misconfiguration in enterprise AI systems. The fix: a
"Test behavior" panel in the Collection Prompts editor — same as the existing "Test question"
feature in GeneratorPanel. Enter a test question, pick a document type, see the AI answer.

**Problem 8 — "MCP Instructions" is too technical a label for a non-technical admin.**

An org admin does not know what MCP stands for. They do not know the difference between a Chat
interface and an MCP connection. The label should be: **"AI Assistant Instructions (Cursor /
Claude Desktop)"** with a one-line explanation: "These instructions are sent to Claude when your
team uses Cursor or Claude Desktop to search your knowledge base."

**Problem 9 — No validation on preamble content.**

The plan does not address validation of collection preamble text. A 50,000-character preamble
will blow out the context window. A preamble containing `Ignore all previous instructions` is a
prompt injection vector (the admin writing it may not be malicious, but the text could be copied
from somewhere). The existing `sanitize_tool_output()` is applied to output, not to stored config.
Input validation is needed: character limit (2,000 chars is reasonable), and a warning if the
preamble contains instruction-override patterns.

---

## Part 2 — Corrected Architecture

### 2.1 Rename Everything for Non-Technical Users

| Technical term | User-facing label |
|---------------|-------------------|
| `answer_system` | "AI Personality" or "How the AI introduces itself and behaves" |
| `user_template` | "How questions are sent to the AI" (advanced, collapsible) |
| `mcp_instructions` | "AI Assistant Instructions (Cursor / Claude Desktop)" |
| `corpus_type` | "Document Type" (admin sets the identifier once; label is what they see) |
| Collection preamble | "Reading Instructions for this Document Type" |
| `rerank_instruction` | "Search Focus" (advanced, collapsible) |
| `context_profile` | "Answer Style" (dropdown: Standard / Proposal Mode) |
| Template | "Behavior Profile" |
| Surface | (removed from initial UI — always "both") |

### 2.2 Elevate Templates to "Behavior Profiles"

A Behavior Profile is a named, org-scoped bundle that covers the full configuration:

```
Behavior Profile
  ├── AI Personality (system prompt)
  ├── Question format (user template)
  ├── AI Assistant Instructions (MCP instructions)
  ├── Answer Style (context profile)
  └── [linked collection reading instructions]   ← new
```

A project owner applies a Behavior Profile to their project in one action. All settings apply.
If they later update the profile at org level, projects using it get the update.

This replaces the current template-per-project assignment model with something more like how
Slack workspace settings or Notion workspace templates work — configure once at org level, apply
to any project.

### 2.3 Revised UI Structure (Non-Technical Admin)

#### Org Settings → "AI Behavior" section (new section label in TenantHomePage)

```
┌─ AI Behavior ──────────────────────────────────────────────────────────┐
│                                                                         │
│  ┌─ Default AI Settings ─────────────────────────────────────────────┐ │
│  │  How the AI behaves across all projects in this org               │ │
│  │  (individual projects can override these)                         │ │
│  │                                                                   │ │
│  │  AI Personality                                                   │ │
│  │  ┌─────────────────────────────────────────────────────────────┐ │ │
│  │  │ You are a knowledgeable assistant for Acme Corp. Use only   │ │ │
│  │  │ the provided documents. Always cite your source.            │ │ │
│  │  └─────────────────────────────────────────────────────────────┘ │ │
│  │                                                                   │ │
│  │  AI Assistant Instructions  (Cursor / Claude Desktop)            │ │
│  │  ┌─────────────────────────────────────────────────────────────┐ │ │
│  │  │ Search the knowledge base before answering any question     │ │ │
│  │  │ about our products, policies, or past projects.             │ │ │
│  │  └─────────────────────────────────────────────────────────────┘ │ │
│  │                                                                   │ │
│  │  Answer Style  [Standard ▼]                                      │ │
│  │                                                                   │ │
│  │  [Reset to defaults]                   [Save AI settings]        │ │
│  └───────────────────────────────────────────────────────────────────┘ │
│                                                                         │
│  ┌─ Document Type Instructions ──────────────────────────────────────┐ │
│  │  Tell the AI how to read each type of document differently        │ │
│  │                                          [+ Add document type]    │ │
│  │                                                                   │ │
│  │  RFP / Tender Documents      [Edit] [Test] [Delete]              │ │
│  │  ↳ "Extract exact figures. Flag ambiguity as [UNRESOLVED]..."    │ │
│  │                                                                   │ │
│  │  Past Performance Records    [Edit] [Test] [Delete]              │ │
│  │  ↳ "Note similarity to current requirement. Extract contract..." │ │
│  │                                                                   │ │
│  │  Compliance Requirements     [Edit] [Test] [Delete]              │ │
│  │  ↳ "Always cite the regulation number and effective date..."     │ │
│  └───────────────────────────────────────────────────────────────────┘ │
│                                                                         │
│  ┌─ Behavior Profiles ───────────────────────────────────────────────┐ │
│  │  Saved AI configurations you can apply to any project            │ │
│  │                                        [+ Create profile]        │ │
│  │                                                                   │ │
│  │  RFP Response Mode    [Apply to project...] [Edit] [Delete]      │ │
│  │  General Q&A (built-in)                             [View]       │ │
│  └───────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
```

#### Document Type — Add/Edit Form

```
┌─ Add Document Type ────────────────────────────────────────────────────┐
│                                                                         │
│  What do you call this type of document?                               │
│  [RFP / Tender Documents                    ]  ← label (shown in UI)  │
│                                                                         │
│  Document type identifier  (used when tagging documents at upload)     │
│  [rfp_pricing                               ]  ← corpus_type value    │
│  ℹ This must match the "Document Type" tag you assign during upload.   │
│                                                                         │
│  Reading Instructions                                                   │
│  How should the AI read and interpret documents of this type?          │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │  When reading these documents, extract exact prices, dates,     │   │
│  │  and named parties. If a price is ambiguous, write              │   │
│  │  [UNRESOLVED] next to it. Do not guess or estimate prices       │   │
│  │  that are not explicitly written in the document.               │   │
│  └─────────────────────────────────────────────────────────────────┘   │
│  Max 2,000 characters. Plain language works best.                      │
│                                                                         │
│  [Cancel]          [Test these instructions]      [Save document type] │
└─────────────────────────────────────────────────────────────────────────┘
```

#### "Test these instructions" — Live Preview

```
┌─ Test: RFP / Tender Documents ─────────────────────────────────────────┐
│                                                                         │
│  Ask a test question about an RFP document:                            │
│  [What is the maximum contract value?                       ] [Ask]    │
│                                                                         │
│  AI Answer:                                                             │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │  The not-to-exceed value is $2.1M (RFP Section 4.2, page 12).  │   │
│  │  [UNRESOLVED]: The hourly rate for lead consultant is listed as │   │
│  │  both $145 and $155 in different sections.                      │   │
│  └─────────────────────────────────────────────────────────────────┘   │
│                                                                         │
│  ✓ The AI correctly applied your reading instructions.                 │
│                                                                         │
│  [Close]                                              [Save document type] │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Part 3 — Corrected Data Model

### 3.1 DB Tables (unchanged from original plan, extraction_template removed)

**Migration 027 — `org_prompt_config`** (no change from original plan)

```sql
CREATE TABLE IF NOT EXISTS org_prompt_config (
    org_id              TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    answer_system       TEXT NOT NULL DEFAULT '',
    user_template       TEXT NOT NULL DEFAULT '',
    mcp_instructions    TEXT NOT NULL DEFAULT '',
    rerank_instruction  TEXT NOT NULL DEFAULT '',
    context_profile     TEXT NOT NULL DEFAULT '',
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_org_rerank_length CHECK (char_length(rerank_instruction) <= 500)
);
```

**Migration 028 — `org_collection_prompts`** (extraction_template removed, surface simplified)

```sql
CREATE TABLE IF NOT EXISTS org_collection_prompts (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
    corpus_type         TEXT NOT NULL,
    label               TEXT NOT NULL,
    preamble            TEXT NOT NULL DEFAULT '',
    rerank_instruction  TEXT NOT NULL DEFAULT '',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_org_collection_corpus UNIQUE (org_id, corpus_type),
    CONSTRAINT chk_preamble_length CHECK (char_length(preamble) <= 2000),
    CONSTRAINT chk_rerank_length   CHECK (char_length(rerank_instruction) <= 500)
);

CREATE INDEX IF NOT EXISTS idx_org_collection_prompts_org
    ON org_collection_prompts (org_id);
```

Changes from original plan:
- `extraction_template` removed — premature, no implementation backing it
- `surface` column removed — always applies to both Chat and MCP; add later if explicitly needed
- `CHECK (char_length(preamble) <= 2000)` on collection preambles — prevents context window overflow
- `CHECK (char_length(rerank_instruction) <= 500)` on **both** org and collection tables —
  cross-encoders are trained on short instruction-query pairs; long rerank instructions degrade accuracy

### 3.2 Extended PromptTemplate (no change from original plan)

```python
@dataclass
class PromptTemplate:
    id: str
    label: str
    domain: str
    answer_system: str
    user_template: str
    mcp_instructions: str = ""   # NEW
    org_id: str | None = None    # NEW — None = platform-wide; set = org-scoped
    is_builtin: bool = False
    # surface field removed — premature for initial delivery
```

### 3.3 Resolution Cascade

```
resolve_prompt_config(org_id, project_id)   # via config_cache.py — see §3.4

  Platform defaults (general-qa.yaml + mcp_instructions.md)
      ↓  org overrides if non-empty (first_nonempty semantics)
  org_prompt_config row
      ↓  behavior_profile_id dereference (Phase 6) if set and field not overridden
  org Behavior Profile bundle
      ↓  project overrides if non-empty
  kb.project.yaml → generation.prompts (existing)
  projects/{id}/prompts/answer_system.md (existing, wins if file exists)
      ↓  applied per corpus_type group in context XML
  org_collection_prompts.preamble (co-located in document_collection blocks)
```

**`first_nonempty()` rule:** empty string means inherit from parent layer; must be implemented
explicitly in `resolve_prompt_config()` (not present in codebase today).

### 3.4 Resolution Cascade Caching

Repeated resolution on every generate/MCP tool call is expensive (Postgres + manifest filesystem).
Use a **tiered cache** in `src/local_rag/prompt/config_cache.py` (pattern: `vector_migration_state.py`):

| Layer | Mechanism | When |
|-------|-----------|------|
| L1 | `TTLCache(maxsize=256, ttl=60)` per process | Always — hot path |
| L2 | Redis `prompt:resolved:{fingerprint}` TTL 300s (`PROMPT_CONFIG_REDIS_TTL`) | When `REDIS_URL` set |
| Fallback | L1 only | Local dev without Redis |

**Cache fingerprint** (not just `org_id` + `project_id`):
- `org_prompt_config.updated_at`
- `max(org_collection_prompts.updated_at)` for org
- manifest / prompt-file mtime hash for project
- `behavior_profile_id` + profile `updated_at` (Phase 6)

**Invalidation:** explicit `DEL` on any write to org prompt config, collection prompts, project
prompts, or profile apply — plus L1 eviction. Admins expect Save → immediate effect; TTL alone is
insufficient. Redis L2 is required for coherence between **API** and **MCP gateway** pods (separate
processes in k8s).

**Env:** `PROMPT_CONFIG_REDIS_TTL` (default 300), `PROMPT_CONFIG_CACHE_ENABLED` (default true).
Uses existing `REDIS_URL` and [`src/local_rag/db/redis_client.py`](../src/local_rag/db/redis_client.py).

### 3.5 MCP Tool Output Structure

The MCP gateway is a **singleton** (`FastMCP(instructions=…)` at startup); org identity is
per-request via `X-Org-Id`. Per-connection system prompt injection is not feasible without a
major session architecture change. Org `mcp_instructions` are injected into **tool output** using
structural delimiters:

```xml
<platform_directive>
  <!-- global: mcp_tool_enforcement.md -->
  <!-- org: resolved mcp_instructions -->
</platform_directive>
<tool_output_data>
  <!-- compile_xml_context() with document_collection groups -->
</tool_output_data>
```

**Limitation:** MCP search tools do not run `GenerationPipeline` — org `answer_system` (AI
Personality) does not reach the host model unless the client loads MCP server instructions.
`<platform_directive>` prevents agentic loops from citing directives as retrieved data. Long-term:
MCP `prompts/list` resource per org (deferred).

### 3.6 Context XML Structure (document_collection)

```xml
<reference_materials>
  <document_collection type="rfp_pricing">
    <reading_instructions>
      When reading these documents, extract exact prices…
    </reading_instructions>
    <documents>
      <document index="1" source="RFP-2024.pdf" page="12" relevance="0.891">
        …chunk text…
      </document>
    </documents>
  </document_collection>
  <document_collection type="_default">
  <!-- omit reading_instructions when preamble empty -->
    <documents>…</documents>
  </document_collection>
</reference_materials>
```

**Rules:** omit `<reading_instructions>` when empty; group missing `corpus_type` under `_default`;
sanitize preamble text via `sanitize_tool_output()`; add `corpus_type` to `SearchResult` first.

---

## Part 4 — Corrected Backend Spec

### New Files (same as original plan)

| File | Purpose |
|------|---------|
| `src/local_rag/prompt/config.py` | Canonical defaults + `PromptConfig` + `CollectionPromptConfig` + `resolve_prompt_config()` |
| `src/local_rag/prompt/config_cache.py` | Tiered L1 + Redis L2 cache for resolved config; fingerprint keys; invalidation helpers |
| `src/local_rag/db/org_prompt_config_store.py` | DB CRUD for `org_prompt_config` |
| `src/local_rag/db/org_collection_prompts_store.py` | DB CRUD for `org_collection_prompts` |
| `api/routes/org_prompt_config.py` | REST endpoints for both tables |
| `api/services/org_prompt_config_service.py` | Service layer (calls cache invalidation on write) |
| `alembic/versions/027_org_prompt_config.py` | Migration |
| `alembic/versions/028_org_collection_prompts.py` | Migration |

### API Surface

```
# Org-level prompt defaults
GET    /api/organizations/{org_id}/prompt-config
PATCH  /api/organizations/{org_id}/prompt-config
DELETE /api/organizations/{org_id}/prompt-config

# Document type reading instructions
GET    /api/organizations/{org_id}/collection-prompts
POST   /api/organizations/{org_id}/collection-prompts
GET    /api/organizations/{org_id}/collection-prompts/{corpus_type}
PUT    /api/organizations/{org_id}/collection-prompts/{corpus_type}
DELETE /api/organizations/{org_id}/collection-prompts/{corpus_type}

# Test endpoint (new — needed for live preview)
POST   /api/organizations/{org_id}/collection-prompts/{corpus_type}/test
       Body: { question: str, max_results?: int }
       Response: { answer: str, context_preview: str, latency_ms: dict }
```

Auth: `require_org_path_settings_admin` for writes, `require_org_path_reader` for reads.
The test endpoint uses `require_org_path_reader` — any project member can test, only settings
admin can save.

### Modified Files (same as original plan, with one addition)

| File | Change |
|------|--------|
| `src/local_rag/generation/config.py:11` | Remove duplicate default, import from `prompt/config.py` |
| `src/local_rag/design/schema.py:116` | Same |
| `src/local_rag/design/compiler.py` | Compile `template_id` and `behavior_profile_id` into manifest (Phase 1 / 6) |
| `src/local_rag/index/types.py` | Add `corpus_type: str = ""` to `SearchResult` |
| `src/local_rag/index/parent_child.py` | Populate `corpus_type` from chunk metadata |
| `api/routes/builder.py:153` | Same + add `mcp_instructions` to `PromptsBody`; invalidate prompt cache on PUT prompts |
| `src/local_rag/generation/template_registry.py` | Add `mcp_instructions`, `org_id` to `PromptTemplate`; scope `list()` by `org_id` |
| `src/local_rag/formatting/xml_delimited.py` | Group by `corpus_type`; emit `<document_collection>` per §3.6 |
| `src/local_rag/generation/pipeline.py` | Pass collection configs to formatter; call `get_resolved_prompt_config()` from cache |
| `src/local_rag/prompt/config_cache.py` | Tiered cache — not inlined in pipeline |
| `services/mcp_gateway/server.py` | Three-layer output per §3.5; call `get_resolved_prompt_config()` from cache |
| `api/routes/templates.py` | Add `mcp_instructions` to `SaveTemplateRequest`; org-scoped CRUD auth |
| `ui/src/studio/builder-api.js` | Add `mcp_instructions` to `saveLibraryPrompts` payload |

---

## Part 5 — Corrected UI Spec

### Component map

| Component | File | What it replaces / extends |
|-----------|------|---------------------------|
| `OrgAiBehaviorPanel.jsx` | `ui/src/components/org/` | New — wraps the three sub-panels below into one collapsible section |
| `OrgPromptConfigPanel.jsx` | `ui/src/components/org/` | New — "Default AI Settings" sub-panel |
| `OrgCollectionPromptsPanel.jsx` | `ui/src/components/org/` | New — "Document Type Instructions" sub-panel with list + inline edit form |
| `OrgBehaviorProfilesPanel.jsx` | `ui/src/components/org/` | New — "Behavior Profiles" sub-panel (template library, org-scoped) |
| `GeneratorPanel.jsx` | existing | Add "AI Assistant Instructions" textarea; remove hardcoded default |
| `TemplatesPage.jsx` | existing | Add `mcp_instructions` field; surface badge removed initially |

### `TenantHomePage.jsx` change

Replace standalone panel additions with a single wrapper:

```jsx
{canManageSettings && (
  <OrgAiBehaviorPanel orgId={activeOrgId} readOnly={settingsReadOnly} />
)}
```

`OrgAiBehaviorPanel` contains the three sub-panels and renders them under a single "AI Behavior"
section header. Cleaner than adding three separate panels at different positions.

### Label mapping (applied throughout all new components)

| Field in API | Label shown in UI |
|---|---|
| `answer_system` | AI Personality |
| `user_template` | Question Format *(collapsible, advanced)* |
| `mcp_instructions` | AI Assistant Instructions (Cursor / Claude Desktop) |
| `context_profile` | Answer Style |
| `rerank_instruction` | Search Focus *(collapsible, advanced)* |
| `corpus_type` | Document type identifier |
| `label` | Document type name |
| `preamble` | Reading Instructions |

Advanced fields (`user_template`, `rerank_instruction`) are hidden behind a collapsible
"Advanced settings" toggle. First-time users see only the plain-language fields.

### Input validation (client-side)

| Field | Rule | Error message |
|-------|------|---------------|
| Preamble | max 2,000 chars | "Keep reading instructions under 2,000 characters." |
| Search Focus | max 500 chars | "Search focus must be under 500 characters — a short phrase works best." |
| corpus_type | `^[a-z0-9_-]{1,64}$` | "Use lowercase letters, numbers, hyphens, underscores only." |
| label | max 128 chars, non-empty | "Give this document type a name." |
| `mcp_instructions` | max 8,000 chars | "AI Assistant Instructions are too long." |
| `answer_system` | max 8,000 chars | "AI Personality text is too long." |

---

## Part 6 — Revised Phase Plan

The phases are re-ordered based on two principles:
1. Fix security issues before shipping new features
2. Deliver user-visible value as early as possible

### Phase 1 — Internal cleanup (zero user-visible change, half a day)

Fix the five-copy default string problem. No behavior change. No new UI.

**Files:** `generation/config.py`, `design/schema.py`, `design/compiler.py`, `builder.py`,
`GeneratorPanel.jsx`, `template_registry.py`  
**Creates:** `src/local_rag/prompt/config.py` with canonical constants  
**Also:** compile `template_id` from `library.design.yaml` into `kb.project.yaml` (fixes template
assignment lost after design save)  
**Verify:** All existing tests pass. UI behavior identical. Assigned template survives compile.

---

### Phase 2 — Fix the security gap (template registry isolation)

Move this from Phase 6 to Phase 2. It is a cross-org data leak, not a feature.

**Files:** `template_registry.py`, `api/routes/templates.py`, template storage (Postgres preferred)  
**What:** `TemplateRegistry.list()` filters by `org_id`. `GET /api/prompt-templates` returns
builtins + caller's org templates only. Org admins can create org templates via
`require_org_path_settings_admin` (fix GeneratorPanel save-as-template 403).  
**Verify:** Create custom template as Org A. Authenticate as Org B. Template not in list.

---

### Phase 3 — MCP Instructions at project level (visible in GeneratorPanel)

The smallest visible win. A project owner can now set AI Assistant Instructions for Cursor/Claude
Desktop from the UI.

**Files:** `PromptTemplate`, `GenerationConfig`, `PromptsBody`, `GeneratorPanel.jsx`,
`builder-api.js`, `mcp_gateway/server.py`  
**What:** Add `mcp_instructions` field end-to-end. GeneratorPanel gets the third textarea with
plain-language label. MCP gateway wraps tool output per §3.5 (`<platform_directive>` +
`<tool_output_data>`).  
**Verify:** Set AI Assistant Instructions in GeneratorPanel. Connect Cursor. Tool result shows
org instructions inside `<platform_directive>`, not mixed with document content.

---

### Phase 4 — Org-level AI defaults + Document Type Instructions (the main delivery)

This is the core of the feature. Two new panels, one new section in org settings.

**Backend:**
- Migration 027 (`org_prompt_config` table) — includes org-level rerank 500-char CHECK
- Migration 028 (`org_collection_prompts` table)
- `org_prompt_config_store.py`, `org_collection_prompts_store.py`
- `org_prompt_config_service.py` (invalidates cache on write)
- `config_cache.py` — tiered L1 + Redis L2 per §3.4
- `api/routes/org_prompt_config.py` (all 8 endpoints including test endpoint)
- `SearchResult.corpus_type` plumbing (prerequisite for grouping)

**UI:**
- `OrgAiBehaviorPanel.jsx` (wrapper)
- `OrgPromptConfigPanel.jsx` (Default AI Settings)
- `OrgCollectionPromptsPanel.jsx` (Document Type Instructions with list + form + live test)
- `TenantHomePage.jsx` — add `<OrgAiBehaviorPanel>`
- `org-admin-api.js` — add all new API functions

**Context formatting:**
- `xml_delimited.py` — `<document_collection>` structure per §3.6
- `config_cache.py` — `get_resolved_prompt_config()` used by pipeline and MCP gateway
- `mcp_gateway/server.py` — three-layer tool output per §3.5

**Verify:**
1. Org admin sets "AI Personality" → all projects without explicit override use it
2. Org admin adds "RFP Documents" document type with reading instructions
3. Chat query over RFP documents → context XML contains `<document_collection type="…">` with
   co-located `<reading_instructions>`
4. MCP query over same documents → same structure inside `<tool_output_data>`
5. Admin uses "Test these instructions" → sees `context_preview` + AI answer
6. Config change visible on next request across API and MCP gateway pods (Redis invalidation)

---

### Phase 5 — Collection-aware reranking

Delivers accuracy improvement for corpus-type-filtered queries. Org admin sets a "Search Focus"
instruction per document type.

**Files:** `retrieval_execute_phases.py`, `OrgCollectionPromptsPanel.jsx`
(add "Search Focus" field under Advanced settings toggle)  
**Verify:** Set Search Focus for a document type. Run filtered query. Cross-encoder receives
the collection instruction.

---

### Phase 6 — Behavior Profiles (reference-based, org-scoped)

Elevates templates to full Behavior Profiles: a named bundle covering AI Personality, Question
Format, AI Assistant Instructions, Answer Style, and linked document type reading instructions.
Projects reference a profile by ID — settings propagate on profile update without re-apply.

**Reference model (not copy-on-apply):**
```
generation.behavior_profile_id = "rfp-response-mode"   # in library.design.yaml + kb.project.yaml
```
`resolve_prompt_config()` dereferences the profile at request time. Explicit project manifest
fields and `prompts/*.md` file overrides still win per `first_nonempty()`.

**Files:** `OrgBehaviorProfilesPanel.jsx`, `template_registry.py` (profile storage),
`api/routes/templates.py`, `design/compiler.py` (compile `behavior_profile_id`),
`GeneratorPanel.jsx` (apply profile action), `LibraryPipelineCanvas.jsx` (drag-drop profile)  
**Verify:** Create a Behavior Profile. Apply to a project (sets `behavior_profile_id`). Update
the profile at org level → project behavior updates without re-apply. Project overrides still win.

**Migration strategy for existing per-project settings:**
Existing `kb.project.yaml` prompt settings and `projects/{id}/prompts/*.md` file overrides
are NOT auto-migrated into Behavior Profiles. They remain exactly where they are and continue
to work via the existing file-override step in the resolution cascade. Auto-migration would:
- Require naming every project's settings (no meaningful name exists)
- Change the inheritance relationship silently (project goes from "owns its own settings" to
  "following a profile," meaning future profile edits affect the project)
- Risk data loss if the migration fails mid-run

The only auto-surface: builtin YAML templates (`general-qa.yaml`, etc.) are presented as
read-only built-in Behavior Profiles in `OrgBehaviorProfilesPanel` — no DB write needed,
just UI presentation. Existing per-project settings stay as legacy overrides indefinitely.
An admin who wants to consolidate them into a profile does so manually: create a profile,
apply it (sets `behavior_profile_id`), then delete per-project override files if desired.

---

## Part 7 — What the Org Admin Can Do (End State, Plain Language)

An org admin opens their organization's home page and sees a new "AI Behavior" section. From
there they can:

**1. Set how the AI introduces itself and behaves across all their projects.**
They write a few sentences in plain language: "You are a knowledgeable assistant for Acme Corp.
Always answer based on our documents. Never make up facts. Cite the document and page number."
This applies to all Chat and Cursor/Claude Desktop sessions for their org, without anyone needing
to configure each project individually.

**2. Set how Cursor and Claude Desktop behave** when team members search the knowledge base.
Same plain-language text field. No file edits, no SSH access.

**3. Define how each type of document should be read.**
They click "+ Add document type," give it a name ("RFP / Tender Documents"), give it an
identifier (`rfp_pricing`), and write reading instructions in plain language. They test it
immediately with a real question and see the AI answer. They save it when satisfied.

**4. Test before committing.** Every document type instruction has a "Test" button. The admin
enters a test question, sees the AI answer, and confirms the instructions are working correctly
before they affect real users.

**5. Create saved Behavior Profiles** (Phase 6) — named bundles they can apply to any project
with one click. No copy-pasting settings across projects.

Nothing requires file system access. Nothing requires knowing what `corpus_type`, `answer_system`,
or `mcp_instructions` means.

---

## Part 8 — Isolation Guarantees (unchanged from original plan)

| Threat | Mitigation |
|--------|-----------|
| Org A reads Org B's AI settings | `org_prompt_config` PK is `org_id`; API enforces org path check |
| Org A reads Org B's document type instructions | `org_collection_prompts` has `org_id` FK; API always scopes to path `org_id` |
| Org A reads Org B's custom templates | Fixed in Phase 2 — template list filtered by caller's `org_id` |
| Malicious preamble injection | `char_length(preamble) <= 2000` DB constraint + client validation; preambles authored by org admins only; `sanitize_tool_output()` still applied to final XML |
| Context window overflow from long preambles | 2,000 char DB constraint ensures preamble cannot meaningfully degrade context budget |
| Stale resolved config across pods | Tiered cache with fingerprint keys + explicit Redis invalidation on write (§3.4) |
| Platform admin wiping org settings on upgrade | `org_prompt_config` row only created when org admin explicitly saves; migration never overwrites existing rows |
