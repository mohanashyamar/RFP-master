 Documentation index

**Source of truth for behavior:** the codebase (`api/`, `ui/`, `src/local_rag/`).  
**Source of truth for product intent:** [PRODUCT_VISION.md](PRODUCT_VISION.md) (SmartD).

## Naming (vision vs repository)

| Name | Where it appears | Meaning |
|------|------------------|---------|
| **SmartD** | `PRODUCT_VISION.md` | Product vision and roadmap |
| **RAG Studio** | Product UI (`ui/src/studio/copy.js`) | Shipped operator-facing web app |
| **SmartD API** | `api/main.py` | FastAPI service title |
| **`local_rag`** | `src/local_rag/` | Internal retrieval/ingest kernel (not end-user branded) |
| **Bench** | `ui/src/bench/`, `/api/bench/*` | Developer-only playground (`vector_db/_bench`) |
| **UI build program** | `docs/UI_BUILD_PLAN.md` | Product UI spec + layers 0–3 |

## Start here

| Role | Read first |
|------|------------|
| Product / PM | [PRODUCT_VISION.md](PRODUCT_VISION.md) → [RAG_BUILDER.md](RAG_BUILDER.md) → [RAG_STUDIO.md](RAG_STUDIO.md) |
| Operators / IT | [RAG_STUDIO_IT.md](RAG_STUDIO_IT.md) → [DOCKER.md](DOCKER.md) → [CONFIGURATION.md](CONFIGURATION.md) |
| **Product UI engineers** | [UI_BUILD_PLAN.md](UI_BUILD_PLAN.md) → [UI_IMPLEMENTATION.md](UI_IMPLEMENTATION.md) → [UI_AGENTS.md](../UI_AGENTS.md) |
| Kernel developers | [FRAMEWORK_REQUIREMENTS.md](FRAMEWORK_REQUIREMENTS.md) → [FRAMEWORK.md](FRAMEWORK.md) → [FRAMEWORK_PRODUCT_ANALYSIS.md](FRAMEWORK_PRODUCT_ANALYSIS.md) → [EXTENDING.md](EXTENDING.md) |
| API integrators | OpenAPI `http://localhost:8000/docs` + [API_REFERENCE.md](API_REFERENCE.md) |
| Security / release | [SECURITY_BASELINE.md](SECURITY_BASELINE.md) → [MIGRATION_SMARTD.md](MIGRATION_SMARTD.md) → [DEPENDENCY_AUDIT.md](DEPENDENCY_AUDIT.md) |

## Product & workspace

| Document | Contents |
|----------|----------|
| [PRODUCT_VISION.md](PRODUCT_VISION.md) | SmartD MVP scope, models, hierarchy, post-MVP phases |
| [RAG_STUDIO.md](RAG_STUDIO.md) | Product UI surfaces and operator flows (**as built**) |
| [RAG_BUILDER.md](RAG_BUILDER.md) | Platform/library canvas, design YAML, compile/apply |
| [WORKSPACE_STRUCTURE.md](WORKSPACE_STRUCTURE.md) | Org tree, collections, workspace API, scoped search |
| [MULTI_PROJECT_RUNTIME.md](MULTI_PROJECT_RUNTIME.md) | In-process start/stop, per-project query & ingest |
| [MULTI_PROJECT_PLAN.md](MULTI_PROJECT_PLAN.md) | Multi-library implementation plan (audit) |

## Framework & kernel

| Document | Contents |
|----------|----------|
| [FRAMEWORK_REQUIREMENTS.md](FRAMEWORK_REQUIREMENTS.md) | **Target-state requirements** for `local_rag` as a framework — user stories, what-if catalog, acceptance checklist, implementation status per §1–§10 |
| [FRAMEWORK.md](FRAMEWORK.md) | Golden path, `RAGApp`, public API |
| [FRAMEWORK_PRODUCT_ANALYSIS.md](FRAMEWORK_PRODUCT_ANALYSIS.md) | Gap analysis vs vision (living status) |
| [FRAMEWORK_ROADMAP.md](FRAMEWORK_ROADMAP.md) | Long-form framework conversion plan (engineering backlog) |
| [FRAMEWORK_DEEP_ANALYSIS.md](FRAMEWORK_DEEP_ANALYSIS.md) | Kernel gap analysis (ground truth) |
| [FRAMEWORK_IMPLEMENTATION.md](FRAMEWORK_IMPLEMENTATION.md) | Framework tracker (`B*` / `I*` / `K*` / `N*` / `D*`) |
| [FRAMEWORK_GAP_MATRIX.md](FRAMEWORK_GAP_MATRIX.md) | Code-derived gap matrix (kernel completeness) |
| [IMPROVEMENT_PLAN.md](IMPROVEMENT_PLAN.md) | Full-stack bugs & security (api + kernel + apps) |
| [IMPROVEMENT_IMPLEMENTATION.md](IMPROVEMENT_IMPLEMENTATION.md) | Improvement tracker (`P0`–`P3`) |
| [UI_BUILD_PLAN.md](UI_BUILD_PLAN.md) | SmartD product UI spec (layers, APIs, components) |
| [UI_IMPLEMENTATION.md](UI_IMPLEMENTATION.md) | Product UI tracker (`U0`–`U3`, `Q*`) |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Ingest + hybrid retrieval pipeline |
| [CONFIGURATION.md](CONFIGURATION.md) | Env keys, manifest, encryption, local models |
| [EXTENDING.md](EXTENDING.md) | Plugins, parsers, lifecycle |

## API & integrations

| Document | Contents |
|----------|----------|
| [API_REFERENCE.md](API_REFERENCE.md) | Core REST endpoints (see also `/docs` for full OpenAPI) |
| [MCP_SERVER.md](MCP_SERVER.md) | MCP bridge for assistants |

## Operations

| Document | Contents |
|----------|----------|
| [ADOPTION.md](ADOPTION.md) | What teams own vs framework |
| [SECURITY_BASELINE.md](SECURITY_BASELINE.md) | Platform security profile |
| [SONARQUBE_LOCAL.md](SONARQUBE_LOCAL.md) | Local SonarQube CE + GitHub import + scanner |
| [DOCKER.md](DOCKER.md) | Container deployment (UI + API, volumes, SaaS path) |
| [SECURITY_DEPLOYMENT.md](SECURITY_DEPLOYMENT.md) | Deployment hardening |
| [DATA_DESTRUCTION.md](DATA_DESTRUCTION.md) | Data removal |
| [DEPENDENCY_AUDIT.md](DEPENDENCY_AUDIT.md) | pip-audit process |

## Archive

| Document | Note |
|----------|------|
| [archive/BENCH_UI_AUDIT.md](archive/BENCH_UI_AUDIT.md) | Point-in-time bench UI audit (2026-05-20) |

## Removed files

- `new 1.txt` — informal kernel notes (superseded by framework docs)
- `project_smartd_vision.md` — agent memory stub (superseded by `PRODUCT_VISION.md`)
- `LOW_CODE_BACKLOG.md` — merged into `PRODUCT_VISION.md` §13
