# Agent instructions — improvement plan (full stack)

This file governs work tracked in **`docs/IMPROVEMENT_IMPLEMENTATION.md`** (cross-cutting bugs, security, and tests across **api**, **kernel**, **apps**, and **tests**). Read it at the start of every improvement-session.

For **framework-kernel-only** work (`B*`, `I*`, `K*`, `N*-K`, `D*`), use [AGENTS.md](./AGENTS.md) and [docs/FRAMEWORK_IMPLEMENTATION.md](./docs/FRAMEWORK_IMPLEMENTATION.md) instead.

---

## Program scope

| In scope | Out of scope (unless user expands) |
|----------|-------------------------------------|
| `api/**` — middleware, routes, ingest runtime | `ui/**` — Bench/Product UX (no IDs in improvement plan yet) |
| `src/local_rag/**` — when plan cites kernel files | Rewriting [IMPROVEMENT_PLAN.md](./docs/IMPROVEMENT_PLAN.md) prose in the same PR as fixes |
| `apps/**` — MCP and test servers | Duplicating framework-only refactors already `done` in FRAMEWORK_IMPLEMENTATION without re-verify |
| `tests/**` — per-ID test targets in tracker | |

**Source of truth:** [docs/IMPROVEMENT_IMPLEMENTATION.md](./docs/IMPROVEMENT_IMPLEMENTATION.md)  
**Analysis (required per ID):** [docs/IMPROVEMENT_PLAN.md](./docs/IMPROVEMENT_PLAN.md) — read the matching `### Pn-nn` section before verify/fix; cite **Plan §** when marking `done`.

---

## Mandatory session protocol

### 1. Start

- Read the user’s **improvement slice** (e.g. `I1: P0-01, P0-02`) or continue **next open ID** in slice order (I1 → I5).
- Open matching rows in `IMPROVEMENT_IMPLEMENTATION.md` and the **Plan §** column.
- Open that section in `IMPROVEMENT_PLAN.md` (e.g. `### P0-01 · …`).
- Check **Framework ID** in the overlap table — if framework row is `done`, still satisfy improvement acceptance (e.g. constant-time key compare).

### 2. Verify before coding

For each ID:

1. Read **Plan §** for intent, files, and proposed fix (treat as hypothesis).
2. Grep + read **call chain** in the cited layer (`api/`, `src/local_rag/`, `apps/`).
3. Set `verified-open` and fill **Evidence** (file:line). Note drift from plan in **Notes**.
4. If the finding is false, set `obsolete` and stop that ID.

### 3. Implement

- **Minimal diff** — follow steps in the plan section; no drive-by refactors.
- **Max 700 lines** per touched source file.
- Prefer kernel primitives for retrieval/ingest/search; do not reimplement hybrid search in API/UI.
- One slice = one PR-sized change (typically 1–3 IDs).

### 4. Test

- Use the **Test target** column in the tracker; add tests when missing.
- Examples:
  - `pytest tests/test_api_key_middleware.py -q`
  - `pytest tests/test_api_framework_wiring.py -q`
  - `pytest tests/test_protocol_conformance.py -q` (after P3-02)
- Run targeted pytest per ID; smoke API + kernel after each slice.

### 5. Finish

- Update tracker: `done` + **Plan §** + Evidence + test path.
- Changelog line in `IMPROVEMENT_IMPLEMENTATION.md`.
- Do **not** commit unless the user asks.

---

## Improvement slice catalog (I1–I5)

| Slice | IDs | Focus |
|-------|-----|--------|
| I1 | P0-01 … P0-04 | API blocking |
| I2 | P0-05 … P0-09 | Kernel + apps blocking |
| I3 | P1-01 … P1-07 | High priority |
| I4 | P2-01 … P2-12 | Medium priority |
| I5 | P3-01 … P3-06 | Tests and debt |

**Order:** I1 → I2 → I3 → I4 → I5. **Never skip P0** to work on P2/P3.

---

## Definition of done (per ID)

- [ ] Matching section read in `IMPROVEMENT_PLAN.md` (Plan § cited in tracker)
- [ ] Re-verified in code (Evidence filled)
- [ ] Test added or extended per tracker **Test target**
- [ ] Tracker row `done`
- [ ] No touched source file > 700 lines
- [ ] Appendix checklist items updated when closing a full P0/P1 tranche (optional)

---

## When plan and code disagree

Trust **code**; mark tracker `obsolete`; optional one-line note in plan — do not rewrite the full plan in the same change set.

---

## User message template

```text
Slice: I1 — P0-01, P0-02, P0-03
Program: Improvement plan (api + kernel + apps) — see IMPROVEMENT_AGENTS.md
Out of scope: ui/
```

---

## Commits and PRs

- Commit only when asked.
- PR lists tracker IDs and `pytest` commands; state **improvement program** scope.
- Never commit secrets under `projects/`.
