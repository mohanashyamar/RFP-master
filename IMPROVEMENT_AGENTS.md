# Improvement agents

Use this guide for API, security, and cross-stack fixes.

- Routes live in `api/routes/` and delegate to `api/services/` or `src/local_rag/`.
- Org-scoped query routes require `require_org_path_reader`. Legacy `/api/search` and `/api/generate` use the same reader and structure checks through `legacy_org_from_header`.
- Secrets in `GET /api/config` are masked. A PUT value of `***` does not overwrite a stored secret.
- JWT denylist checks fail closed when `REDIS_URL` is set and Redis cannot be reached.
- See `docs/IMPROVEMENT_IMPLEMENTATION.md` for the verification path.
