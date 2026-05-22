# Agent instructions — `local_rag` framework kernel

This file governs work on the **framework only** (`src/local_rag/`). Read it at the start of every implementation session.

---

## Program scope (current)

| In scope | Out of scope (unless user explicitly expands) |
|----------|-----------------------------------------------|
| `src/local_rag/**` — kernel, contracts, providers, plugins | `api/**` — all **\*-A** and API rows in tracker |
| `tests/**` targeting kernel behavior | `ui/**` — all **U\*** rows |
| `pyproject.toml` entry-points / version (packaging IDs only, e.g. B1, N16) | `apps/**` — reference apps consume kernel later |
| | `docs/**` — **D4**, **D5**, **B3** doc-only (docs program) |

**Do not edit `api/routes/*` or `api/main.py` under this program.** If a fix needs an API consumer, implement the **kernel primitive** (suffix **-K** in tracker) and leave **-A** rows deferred.

**Source of truth:** [`docs/FRAMEWORK_IMPLEMENTATION.md`](docs/FRAMEWORK_IMPLEMENTATION.md)  
**Analysis (required per ID):** [`docs/FRAMEWORK_DEEP_ANALYSIS.md`](docs/FRAMEWORK_DEEP_ANALYSIS.md) — read the matching **§ heading** before verify/fix; cite it when marking `done`.

**Cross-cutting improvement program (api/apps/security):** [`IMPROVEMENT_AGENTS.md`](IMPROVEMENT_AGENTS.md) · [`docs/IMPROVEMENT_IMPLEMENTATION.md`](docs/IMPROVEMENT_IMPLEMENTATION.md) · [`docs/IMPROVEMENT_PLAN.md`](docs/IMPROVEMENT_PLAN.md) — use for `P0`–`P3` IDs, not this file.

**Product UI program (port 3000):** [`UI_AGENTS.md`](UI_AGENTS.md) · [`docs/UI_IMPLEMENTATION.md`](docs/UI_IMPLEMENTATION.md) · [`docs/UI_BUILD_PLAN.md`](docs/UI_BUILD_PLAN.md) — use for `U0`–`U3` / `Q*` IDs, not this file.

---

## Mandatory session protocol

### 1. Start

- Read the user’s **framework slice** (e.g. `F2: B4, B6`) or continue **next open ID** in slice order (F1 done: B2, B5).
- Open matching rows in `FRAMEWORK_IMPLEMENTATION.md` and the **Deep analysis §** column.
- Open that section in `FRAMEWORK_DEEP_ANALYSIS.md` (e.g. `### B4 — …`).
- Reject work on rows marked `deferred` unless the user expands scope.

### 2. Verify before coding

For each ID:

1. Read **Deep analysis §** for intent, files, and proposed fix (treat as hypothesis).
2. Confirm files live under `src/local_rag/` (or `pyproject.toml` for packaging).
3. Grep + read **call chain** inside the kernel.
4. Set `verified-open` and fill **Evidence** (file:line). Note any drift from deep analysis in **Notes**.
5. If the finding is false, set `obsolete` and stop that ID.

### 3. Implement

- **Only** `src/local_rag/` (+ `pyproject.toml` when the tracker ID is packaging).
- **One slice = one PR-sized change** (typically 1–3 IDs).
- No retrieval/ingest logic in API/UI — kernel types only: `RetrievalEngine`, `IngestPipeline`, `IndexBackend`, `RAGApp`, `GenerationPipeline`.
- **Max 700 lines** per touched source file.
- **Minimal diff** — no drive-by refactors.

### 4. Test

- Tests live in `tests/` but must assert **kernel** behavior (no FastAPI TestClient unless user expands to API program).
- Examples:
  - `pytest tests/test_plugin_registry.py -q`
  - `pytest tests/test_rag_app_lifecycle.py -q`
  - `pytest tests/generation/ -q`
  - `pytest tests/test_config_builder_merge_order.py -q`
  - `pytest tests/test_contracts_compliance.py -q`

### 5. Finish

- Update tracker: `done` + **Deep analysis §** + Evidence + test path.
- Example Notes: `Deep analysis: §2 B4 | Evidence: registry.py:49 get_reranker_registry`.
- Changelog line in `FRAMEWORK_IMPLEMENTATION.md`.
- Do **not** commit unless the user asks.

---

## Architecture rules

From `.cursor/rules/rag-studio-framework.mdc`:

- `kb.project.yaml` + `apply_project()` / `validate_project()`.
- `index_fingerprint` for model changes; `probe_model()` for unknown models.
- No vendor names in public kernel APIs.
- Contracts in `local_rag.contracts.*`; extend via plugins/registry, not ad hoc API code.

---

## Framework slice catalog (F1–F8)

| Slice | IDs | Focus |
|-------|-----|--------|
| F1 | B2, B5 | LLM sync contract, export templates |
| F2 | B4, B6, B7, B10 | Plugins, workspace on duplicate, generation validation, EP discovery |
| F3 | B8, B13, B14 | RAGApp hooks, generation cleanup, reranker batching |
| F4 | B12, B15-K, B16, B17 | Ingest config, catalog cache clear, vectorstore, BM25 encryption |
| F5 | I3, I4, I5, I12 | Cloud rerank, quarantine, thread-safe gen, scoped search lock |
| F6 | I7-K, I9–I11, N2, N3, N5, N9 | Credentials delete, workspace cache, snippet, fingerprint, registry, health, copy_with |
| F7 | I8-K, I6, N4-K, N6–N8, N10-K, N11-K, N12–N14 | Archive restore, manager LRU, streaming primitive, ingest/generation hardening |
| F8 | Remaining KERNEL N, I1–I2, K, D1–D3, D6–D8 | Plugins, security, traces, debt |

**F0 (optional):** B1 — package version alignment.

**Order:** F1 → F2 → … → F8. Do not start F7 streaming (N4-K) before F5 thread-safety (I5/N5).

---

## Deferred programs (do not touch in framework sessions)

| Program | Examples | Kernel handoff |
|---------|----------|----------------|
| **API** | B9, B11, B18, N4-A, N10-A, N23 | Kernel exposes stream, progress callback, `probe_health`, etc. |
| **UI** | U1–U11 | After API |
| **Docs** | D4, D5, B3 doc-only | Independent |

---

## Definition of done (per ID)

- [ ] Matching section read in `FRAMEWORK_DEEP_ANALYSIS.md` (§ cited in tracker)
- [ ] Verified under `src/local_rag/` (Evidence filled)
- [ ] Kernel unit/integration test added or extended
- [ ] No `api/` or `ui/` files changed
- [ ] Tracker row `done`
- [ ] No touched kernel source file > 700 lines

## Bulk / agent runs

When completing multiple IDs in one session:

- Work **F2 → F8** in order; one ID at a time inside a slice.
- After each ID: update tracker + changelog before starting the next.
- Run targeted pytest per ID; run a broader kernel smoke after each slice (F2, F3, …).
- Already **done:** B2, B5 (F1). Skip **deferred** and **done** rows.

---

## User message template

```text
Slice: F1 — B2, B5
Program: framework kernel only (src/local_rag/) — see AGENTS.md
Out of scope: api/, ui/, apps/
```

---

## When analysis and code disagree

Trust **code**; mark tracker `obsolete`; optional one-line note in deep analysis — do not rewrite the full analysis in the same change set.

---

## Commits and PRs

- Commit only when asked.
- PR lists tracker IDs and `pytest` commands; state **framework-only** scope.
- Never commit secrets under `projects/`.
