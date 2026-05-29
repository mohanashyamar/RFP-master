# Security baseline (platform)

Conditional / baseline profile for vector DB + MCP path:

| Control | Setting |
|---------|---------|
| Local inference gate | `CLOUD_INFERENCE_ENABLED=false`, `MCP_REQUIRE_LOCAL_INFERENCE=true` |
| Log redaction | `MCP_LOG_REDACT=true` (default) |
| Optional DB encryption | `SMARTD_DB_ENCRYPTION_KEY` |
| Retrieval audit | `RETRIEVAL_AUDIT_ENABLED=true` |
| Dependency audit | `scripts/run_pip_audit.ps1` — see [DEPENDENCY_AUDIT.md](DEPENDENCY_AUDIT.md) |
| Data destruction | [DATA_DESTRUCTION.md](DATA_DESTRUCTION.md) |

Bench API/UI is not in production security scope unless explicitly expanded.

## Production API authentication

Set `SMARTD_API_KEY` on every network-accessible deployment. When unset, all `/api/*` routes (including log tail and retrieval audit) are open except `/api/health` and `/api/status`.

The RAG Studio UI must **not** embed the key in the Vite bundle. With Docker, nginx injects `X-API-Key` via `proxy_set_header` in `docker/ui/nginx.conf.template`.

Optional dev-only bypass: `SMARTD_ALLOW_INSECURE_API=true` (never use in production).

## TLS / HTTPS

Production deployments must not expose the API or UI on plain HTTP across untrusted networks.

| Layer | Recommendation |
|-------|----------------|
| Edge | Terminate TLS at a load balancer, ingress controller, or reverse proxy (nginx, Traefik, cloud ALB) |
| UI container | [`docker/ui/nginx.conf.template`](../docker/ui/nginx.conf.template) serves HTTP on port 8080 for **local Docker only** |
| API container | Uvicorn listens on HTTP inside the compose network; only the edge proxy should be public |

Minimum checks:

- Redirect HTTP → HTTPS at the edge.
- Use TLS 1.2+ with a valid certificate (Let's Encrypt or corporate CA).
- Forward `X-Forwarded-Proto` and `X-Forwarded-For` so the API can build correct URLs if needed later.
- Keep `SMARTD_API_KEY` off the public internet except via the TLS-terminated proxy (nginx injects `X-API-Key` to the API service).

See also [DOCKER.md](DOCKER.md) for compose networking notes.

## API key scoping

- **`SMARTD_API_KEY`**: single admin key (all organizations).
- **`SMARTD_API_KEYS`**: JSON map `secret -> [org_id, ...]` or `["*"]` for admin. Organization HTTP routes and MCP tools return **403** when the key cannot access the requested `org_id`.
- Dev mode (`LOCAL_RAG_DEV_MODE=1`) may run without keys; production requires `SMARTD_API_KEY` or `SMARTD_API_KEYS` unless `SMARTD_ALLOW_INSECURE_API=true`.

Post-MVP RBAC may add per-role scopes (`read`, `ingest`, `admin`); see product Phase 7.
