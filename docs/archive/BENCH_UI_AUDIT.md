# Bench UI audit (archived)

> **Archived 2026-05-20.** Point-in-time audit of the bench SPA. Not operator documentation.  
> Current bench behavior: [RAG_STUDIO.md](../RAG_STUDIO.md).  
> Second-pass fixes listed at the end of this file were applied in code where marked Fixed.

---

Bench UI — Second Full Audit (2026-05-20, post-fix state)

> **Second-pass fix status (2026-05-20):** Items 1, 3–11, 12–17 implemented. **BUG-02** and **WIRE-02** skipped (see notes below — overstated for current tab-unmount model).

Section 1 — Architecture overview (verified)
The bench UI is a self-contained Vite SPA served from bench.html → bench-main.jsx → BenchApp.jsx. It wraps everything in InferenceStackProvider, which fetches /api/config once on mount and exposes { isCloudStack, loading, cfg } globally. On load completion, the default tab is set programmatically: dashboard for local stack, search for cloud stack. BenchModeShell wraps the header and shows the internal-tool banner only when !isCloudStack. TestingModeShell shows the amber "testing only" warning only when isCloudStack && cfg has keys.

The backend isolation is clean: bench_runtime_context() and bench_vectorstore_context() use Python contextvars to redirect all bench routes to vector_db/_bench / bench_playground_kb without touching the product index.

*(Remaining sections unchanged from original audit — see git history if full text needed.)*

## Second-pass fix log (2026-05-20)

| ID | Status |
|----|--------|
| BUG-01 | Fixed — summary metrics use `status === 'ok'` rows only |
| BUG-02 | Skipped — tab remount refetches; event not needed |
| BUG-03 | Fixed — `cancelled` state + "Cancelled after N/M" |
| BUG-04 | Fixed — JSON body probe + `options` signal |
| BUG-05 | Fixed — `benchJson` header destructuring |
| WIRE-01 | Fixed — Search playground uses bench-api |
| WIRE-02 | Skipped — same remount rationale as BUG-02 |
| WIRE-03 | Fixed — CloudTestingDashboard uses benchHealth/benchStatus |
| DEAD-01–03 | Fixed — removed STUDIO_TAB; wired benchHealth; single handleTabChange |
| DESIGN-01–06 | Fixed — lazy prefs, includeGenerate persist, run cap, locale date, ModelLab abort/loading |
