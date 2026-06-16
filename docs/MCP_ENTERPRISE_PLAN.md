# MCP Enterprise Security & Feature Plan

**Status:** Plan — not yet implemented  
**Source of truth:** Live code reads across 7 independent agents, 2026-06-15  
**Supersedes:** `docs/MCP_MULTITENANT_ANALYSIS.md`  
**Scope:** All gaps in auth, RBAC, rate limiting, audit, isolation, new tools, provisioning, and infrastructure

---

## How to Read This Document

Every finding is grounded in exact file paths and line numbers read from the live codebase — no assumptions, no doc references. Each section states what the code does today, what is missing, and the exact implementation location.

---

## 1. Current MCP Gateway Architecture (What Is True Today)

### 1.1 Process and Transport

The MCP gateway is a standalone Python process (`services/mcp_gateway/`) on port 8081 using `streamable-http` only (stdio/SSE removed). It runs as a single process serving all orgs concurrently.

**Entry point:** `services/mcp_gateway/server.py`  
**Middleware stack (execution order):**

```
McpApiKeyMiddleware   (auth.py)        — API key only; no JWT
McpOrgHeaderMiddleware (org_header.py) — X-Org-Id header binding
```

REST API middleware stack for comparison (`src/local_rag/adapters/fastapi/factory.py:147–178`):

```
ApiKeyMiddleware        — JWT + API key, denylist, password change, MFA
RateLimitMiddleware     — per-bucket throttling
RequestLoggingMiddleware
CorrelationIdMiddleware
SecurityHeadersMiddleware
TrustedHostMiddleware   (optional)
CORSMiddleware
```

**MCP has 2 middlewares. REST has 7. The delta is 5 security controls entirely absent from MCP.**

### 1.2 The Three Existing Tools

| Tool | File:Line | What It Does |
|------|-----------|--------------|
| `list_workspace_organizations()` | `server.py:152` | Lists orgs filtered by API key scope |
| `search_org_knowledge()` | `server.py:174` | Hybrid search with reranking |
| `get_org_knowledge_base_status()` | `server.py:314` | Reports chunk count, files, embedding model |

### 1.3 Session Instructions — Critical Design Issue

`services/mcp_gateway/server.py:134–143`:

```python
def _gateway() -> FastMCP:
    return FastMCP(
        "smartd-org-kb",
        instructions=_load_instructions(),   # called ONCE at module import
        ...
    )

mcp = _gateway()
```

`_load_instructions()` at line 64 calls `_org_directory_section()` at line 47, which reads the entire workspace manifest and compiles **every org ID and display name** into a single string. This string is sent to **every MCP client at session initialization**, regardless of the client's API key scope.

**Result:** Any Cursor or Claude Desktop client connecting to this MCP server can enumerate all organizations in the workspace just by reading the server's `initialize` response — before calling any tool.

---

## 2. Authentication Gap — JWT Users Locked Out of MCP

### 2.1 What the Code Shows

`services/mcp_gateway/auth.py` — 47 lines, entire file:

- Imports only: `authenticate_api_key`, `bind_request_api_key_scope`, `legacy_admin_key`, `load_scoped_api_keys`, `production_requires_api_key`, `resolve_api_key_from_headers`
- No import of `decode_access_token`, `bind_request_principal`, `UserScopeSnapshot`, `is_access_token_jti_denied`
- Line 36: `resolve_api_key_from_headers()` only looks for `X-API-Key` header
- A request with only `Authorization: Bearer eyJ0...` hits line 36, finds no API key, and receives **401**

`api/middleware/api_key.py:329–332` (REST dual-path — what MCP is missing):

```python
bearer_response = await self._handle_bearer_auth(request, call_next)
if bearer_response is not None:
    return bearer_response
return await self._handle_api_key_auth(request, call_next)
```

### 2.2 What JWT Auth Provides (Already Built, Unused in MCP)

| Function | File | What It Does |
|----------|------|--------------|
| `resolve_bearer_token()` | `src/local_rag/security/jwt_auth.py` | Extracts Bearer prefix |
| `decode_access_token()` | `jwt_auth.py:124` | Decodes + validates JWT |
| `is_access_token_jti_denied()` | `jwt_denylist.py:45` | Redis denylist check, fail-closed |
| `load_user_scope_snapshot()` | `user_scope_cache.py:60` | Loads org_roles from `user_org_grants` |
| `bind_request_principal()` | `request_principal.py:22` | Binds `RequestPrincipal` to context |
| `bind_request_api_key_org_roles()` | `api_key_registry.py:194` | Binds role dict to context |

`AccessTokenClaims` (jwt_auth.py): `user_id`, `jti`, `token_version`, `is_platform_admin`, `exp`

`UserScopeSnapshot` (user_scope_cache.py:14–24): `is_active`, `is_platform_admin`, `org_roles: dict[str, str]`, `token_version`, `must_change_password`

`org_roles` is populated from `user_org_grants` table: `{org_id: role}` where role is `member` or `org_admin`.

### 2.3 Impact

A platform user who has logged in via `/api/auth/login` and has JWT tokens **cannot use MCP at all** unless an org admin separately creates an API key and shares it. This is the root blocker for JWT-native user onboarding to MCP.

### 2.4 Fix Location

**File:** `services/mcp_gateway/auth.py`  
**Change:** Add a `_handle_bearer_auth()` branch before the API key check. Reuse all existing functions. Dual-path: JWT first, API key fallback.

**New imports needed:**
```python
from local_rag.security.jwt_auth import decode_access_token, is_jwt_configured, resolve_bearer_token
from local_rag.security.jwt_denylist import is_access_token_jti_denied
from local_rag.security.user_scope_cache import load_user_scope_snapshot
from local_rag.security.request_principal import bind_request_principal, RequestPrincipal
from local_rag.security.api_key_registry import bind_request_api_key_org_roles
from local_rag.db.user_store import get_user_by_id
```

**Logic (mirrors `api/middleware/api_key.py:121–230`):**
1. Check `Authorization` header for `Bearer ` prefix
2. `decode_access_token(bearer)` — returns None on invalid/expired
3. `is_access_token_jti_denied(claims.jti)` — return 401 if denied
4. `load_user_scope_snapshot(claims.user_id)` — check `is_active`, `token_version` match, `must_change_password`
5. If `must_change_password` → return 403 with `code: "must_change_password"`
6. Check `mfa_enrollment_required(user)` → return 403 with `code: "mfa_enrollment_required"`
7. `bind_request_principal(RequestPrincipal(user_id=..., is_platform_admin=..., email=...))`
8. `bind_request_api_key_scope(snapshot.org_grants if not platform_admin else frozenset({"*"}))`
9. Proceed; reset in `finally`

**K8s note:** `JWT_SECRET_KEY` is already mounted in `k8s/mcp-gateway-deployment.yaml:84–88` from `smartd-identity` secret. No infra change needed.

---

## 3. RBAC Enforcement Gap — Role Context Never Bound in MCP

### 3.1 What the Code Shows

**REST path — what binds roles** (`api/middleware/api_key.py:221`):
```python
bind_request_api_key_org_roles(org_roles)   # dict[org_id, role] per API key
```

**MCP path — what is missing** (`services/mcp_gateway/auth.py:42`):
```python
bind_request_api_key_scope(auth.org_scope)
# bind_request_api_key_org_roles(auth.org_roles)  ← NEVER CALLED
```

`authenticate_api_key()` returns `ApiKeyAuthResult(org_scope, org_roles)` — both fields populated. Only `org_scope` is bound. `org_roles` is silently discarded.

**`api_key_orgs` table** (`schema_sql.py:154–162`):
```sql
CREATE TABLE IF NOT EXISTS api_key_orgs (
    key_id BIGINT NOT NULL REFERENCES api_keys(id),
    org_id TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',
    PRIMARY KEY (key_id, org_id),
    CONSTRAINT chk_api_key_orgs_role CHECK (role IN ('member', 'readonly'))
)
```

An org admin can create a `readonly` API key for a specific org. That key's role is parsed by `authenticate_api_key()` but the role is never stored in context during MCP requests. The role check chain (`resolve_effective_org_role()` → `require_org_reader()`) is never called in MCP tools.

### 3.2 Current Tool-Level Checks

**`validate_tool_org_id()`** (`src/local_rag/org/request_scope.py:71–80`):
- `assert_org_id(org_id)` — format check only
- `assert_api_key_allows_org(org_id)` — checks org_id in scope frozenset
- **No role check whatsoever**

**`assert_api_key_allows_org()`** (`api_key_registry.py:206–221`):
- Line 208–209: If `scope is None` → returns silently (dev mode bypass)
- Line 228–238: `warn_platform_scoped_api_keys()` — only warns `*` scope keys, never blocks

### 3.3 Permission System (Confirmed in Code)

`src/local_rag/db/org_custom_roles_types.py:8–21`:
```python
PERM_STRUCTURE_MANAGE = "structure:manage"
PERM_MEMBERS_MANAGE   = "members:manage"
PERM_SETTINGS_MANAGE  = "settings:manage"
PERM_INGEST_MANAGE    = "ingest:manage"
ADMIN_PERMISSIONS     = frozenset(KNOWN_PERMISSIONS)  # all 4
MEMBER_PERMISSIONS    = frozenset()                   # none
```

Custom roles exist in DB with arbitrary permission subsets. MCP never consults them.

### 3.4 Fix Location

**Fix 1 — Bind org_roles in middleware** (`services/mcp_gateway/auth.py:42`):
```python
bind_request_api_key_scope(auth.org_scope)
bind_request_api_key_org_roles(auth.org_roles)   # ADD THIS
# finally block:
bind_request_api_key_org_roles(None)             # ADD THIS
```

Add `bind_request_api_key_org_roles` to the import from `api_key_registry`.

**Fix 2 — Add role checks in tool handlers** (`services/mcp_gateway/server.py`):

After `resolve_effective_org_id()` in each tool, call the appropriate `require_org_*()`:
```python
# search_org_knowledge — after line 202
from api.deps.org_role import require_org_reader
org_id = resolve_effective_org_id(org_id)
require_org_reader(org_id)   # member, org_admin, readonly API key

# get_org_knowledge_base_status — after line 323
require_org_reader(org_id)   # same
```

`resolve_effective_org_role()` (`api/deps/org_role.py:54–80`) already handles both JWT principal (via `get_request_principal()`) and API key roles (via `get_request_api_key_org_roles()`). No new logic needed — just call it.

---

## 4. Security Policy Bypass — Denylist, Password Change, MFA

### 4.1 JWT Token Revocation Bypass

**REST** (`api/middleware/api_key.py:127`):
```python
if claims is None or is_access_token_jti_denied(claims.jti):
    return None
```

**MCP:** No denylist check at any point.

`jwt_denylist.py:45–64`: Redis-backed. Fail-closed — if Redis is set and unavailable, token is **denied**. JTI stored as `auth:deny:{jti}` with TTL matching token expiry.

**Impact:** User logs out → JTI added to Redis denylist → REST API rejects all subsequent calls → MCP accepts the same token until natural expiration (default: several hours).

`REDIS_URL` is already mounted in the MCP K8s deployment (`mcp-gateway-deployment.yaml:71`). The Redis connection is available.

### 4.2 Password Change Policy Bypass

**REST** (`api/middleware/api_key.py:149–164`):
- Loads `UserScopeSnapshot`
- If `snapshot.must_change_password` → 403 with `code: "must_change_password"`
- Allowed bypass paths: only `/api/auth/change-password`, `/api/auth/logout`, MFA setup paths

**MCP:** No snapshot check at any point.

**Impact:** Admin forces user to change password (e.g., after suspected compromise). User's REST API access is blocked. Same user's API key or JWT continues to work against MCP.

### 4.3 MFA Enforcement Bypass

**REST** (`api/middleware/api_key.py:88–106`):
- Calls `mfa_enrollment_required(user)` which reads org-level security policy
- Returns 403 with `code: "mfa_enrollment_required"` if org requires MFA and user hasn't enrolled

**MCP:** No MFA check at any point.

**Impact:** Org policy requires MFA. User hasn't enrolled. REST API blocks all requests. MCP provides a full backdoor to the same org data.

### 4.4 Fix Location

All three fixes land in the `_handle_bearer_auth()` method added to `services/mcp_gateway/auth.py` (described in Section 2.4). The snapshot load happens once per JWT request and covers all three checks.

For API key users: password-change and MFA enforcement may not apply (API keys are not user-authenticated). This matches REST behavior — the middleware only checks these when a bearer token is present.

---

## 5. Rate Limiting — Entirely Absent from MCP

### 5.1 What the Code Shows

`api/middleware/rate_limit.py:31`:
```python
if not rate_limit_enabled() or not request.url.path.startswith("/api"):
    return await call_next(request)
```

MCP gateway paths do not start with `/api`. This line explicitly skips rate limiting for all MCP requests.

`src/local_rag/security/rate_limit/policy.py:10–15` — `RateLimitPolicyKind`:
```python
class RateLimitPolicyKind(str, Enum):
    GENERAL         = "general"
    AUTH_LOGIN      = "auth_login"
    INGEST_START    = "ingest_start"
    INGEST_ORG_START = "ingest_org_start"
```

No `MCP_TOOL` kind exists. No MCP-specific rate limit policy is defined anywhere.

`check_rate_limit_async()` (`src/local_rag/security/rate_limit/service.py`) is never called anywhere in `services/mcp_gateway/`.

### 5.2 Impact

A single API key can call `search_org_knowledge` at arbitrary rate. Each call hits the embedding server, vector DB, and reranker. All orgs sharing those resources are affected. No per-org or per-key throttle exists.

### 5.3 Fix Location

**Step 1:** Add `MCP_TOOL` to `RateLimitPolicyKind` in `src/local_rag/security/rate_limit/policy.py`:
```python
MCP_TOOL = "mcp_tool"
```

And add its policy in `policy_for_kind()`:
```python
if kind == RateLimitPolicyKind.MCP_TOOL:
    return RateLimitPolicy(
        kind=kind,
        limit_per_minute=_env_int("MCP_TOOL_RATE_LIMIT_PER_MINUTE", "60"),
        fail_closed=False,   # don't block if Redis is down
    )
```

**Step 2:** Create `services/mcp_gateway/rate_limit.py`:
```python
"""Per-key rate limiting for MCP tool calls."""
import hashlib
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from local_rag.security.api_key_registry import resolve_api_key_from_headers
from local_rag.security.rate_limit.policy import RateLimitPolicyKind, rate_limit_enabled
from local_rag.security.rate_limit.service import check_rate_limit_async

_HEALTH_PATHS = frozenset({"/health"})

class McpRateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path in _HEALTH_PATHS or not rate_limit_enabled():
            return await call_next(request)
        key = resolve_api_key_from_headers(request.headers) or (
            request.client.host if request.client else "anon"
        )
        bucket = hashlib.sha256(key.encode()).hexdigest()[:24]
        result = await check_rate_limit_async(
            kind=RateLimitPolicyKind.MCP_TOOL,
            bucket_key=bucket,
            org_id=None,
        )
        if result.unavailable:
            return JSONResponse(status_code=503, content={"detail": "Rate limiting temporarily unavailable."})
        if result.limited:
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded."})
        return await call_next(request)
```

**Step 3:** Add to `services/mcp_gateway/server.py:run()` before existing middlewares:
```python
from services.mcp_gateway.rate_limit import McpRateLimitMiddleware
app.add_middleware(McpRateLimitMiddleware)
```

---

## 6. Audit Logging Gap — MCP Writes to Flat File Only

### 6.1 What the Code Shows

**REST API audit** — `src/local_rag/db/audit.py:41–69`:
- `audit_log(action, org_id, user_id, api_key_id, actor_ip, resource_type, resource_id, metadata)`
- Fire-and-forget queue write — never blocks the request path
- Written to `data_audit_log` Postgres table

`data_audit_log` schema (`schema_sql.py:164–177`):
```sql
CREATE TABLE IF NOT EXISTS data_audit_log (
    id BIGSERIAL PRIMARY KEY,
    event_time TIMESTAMPTZ NOT NULL DEFAULT now(),
    org_id TEXT NOT NULL REFERENCES organizations(org_id),
    user_id UUID REFERENCES users(id),
    api_key_id BIGINT REFERENCES api_keys(id) ON DELETE SET NULL,
    actor_ip INET,
    action TEXT NOT NULL,
    resource_type TEXT,
    resource_id TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'
)
```

Queryable via `query_data_audit_log()` (audit.py:108–166) with filters on `org_id`, `user_id`, `action`, time range.

**MCP audit** — `services/mcp_gateway/server.py:262–270`:
```python
log_retrieval_event(
    tool="search_org_knowledge",
    query=query,
    status=status or "ok",
    result_count=len(ranked),
    sources=sources,
    top_score=top_score,
    extra={"org_id": org_id},
)
```

`log_retrieval_event()` (`src/local_rag/retrieval_audit.py`) writes to a flat JSONL file (`retrieval_audit.jsonl`). Not queryable. Not Postgres. Not included in org audit exports.

`list_workspace_organizations()` and `get_org_knowledge_base_status()` write nothing to any audit log.

### 6.2 Impact

Security audit requirement: "show all data access operations for org-a in the last 30 days." `query_data_audit_log(org_id="org-a")` returns REST operations only. All MCP searches, status checks, and org listings are invisible to the audit system.

### 6.3 Fix Location

Add `audit_log()` calls in `services/mcp_gateway/server.py` at the end of each tool:

**`search_org_knowledge` — after line 270:**
```python
from local_rag.db.audit import audit_log
audit_log(
    action="mcp_search",
    org_id=org_id,
    resource_type="knowledge_base",
    resource_id=f"org:{org_id}",
    metadata={"result_count": len(ranked), "status": status or "ok"},
)
```

**`get_org_knowledge_base_status` — before return at line 357:**
```python
audit_log(action="mcp_status_check", org_id=org_id, resource_type="knowledge_base")
```

**`list_workspace_organizations` — before return at line 171:**
```python
audit_log(action="mcp_list_orgs", resource_type="organization", metadata={"count": len(records)})
```

---

## 7. Org Enumeration via Session Instructions

### 7.1 What the Code Shows

`services/mcp_gateway/server.py:47–66`:

```python
def _org_directory_section() -> str:
    manifest = load_workspace(create_if_missing=False)
    lines = ["\n\n## WORKSPACE ORGANIZATIONS", ...]
    for record in manifest.organizations:
        lines.append(f"- **{record.display_name}** (`{record.id}`)")
    return "\n".join(lines)

def _load_instructions() -> str:
    text = _INSTRUCTIONS_PATH.read_text(encoding="utf-8")
    return text + _org_directory_section()
```

`_gateway()` at line 134 calls `_load_instructions()` **once at module import** and passes the result to `FastMCP(instructions=...)`. FastMCP sends this in the `initialize` response to every connecting client.

**Every client learns every org ID and display name regardless of API key scope.** The `list_workspace_organizations()` tool filters by scope (line 162), but the session instructions deliver the full list before any tool is called.

### 7.2 Fix

Remove `_org_directory_section()` from `_load_instructions()`. The org directory is better served by the `list_workspace_organizations()` tool which already applies scope filtering. The instructions file should be org-agnostic guidance only.

**`services/mcp_gateway/server.py:64–66`** — change to:
```python
def _load_instructions() -> str:
    return _INSTRUCTIONS_PATH.read_text(encoding="utf-8")
```

Delete the `_org_directory_section()` function (lines 47–61). Update `mcp_instructions.md` to tell clients to call `list_workspace_organizations()` to discover available orgs instead.

---

## 8. Cross-Org Isolation — Assessment

### 8.1 Module-Level Singletons (All Confirmed Safe)

| Variable | File:Line | Holds Org Data? | Verdict |
|----------|-----------|-----------------|---------|
| `_rag_app` | `server.py:44` | No — shared singleton, org context injected per-request | SAFE |
| `_tool_enforcement_cache` | `server.py:69` | No — platform-wide static file | SAFE |
| `_startup_done` | `server.py:43` | No — lifecycle flag | SAFE |
| `_L1` cache | `config_cache.py:15` | Yes, but keyed by SHA256(org_id+project_id+timestamps) | SAFE |
| `_workspace_cache` | `workspace/loader.py:23` | Platform manifest (all orgs) — not org-private | SAFE |
| `_org_registry` | `org_registry.py:182` | `_org_warm` keyed per-org — no cross-org bleed | SAFE |
| `platform_mcp_instructions()` | `defaults.py:22` | No — static file, `@lru_cache` | SAFE |
| `platform_mcp_tool_enforcement()` | `defaults.py:27` | No — static file, `@lru_cache` | SAFE |

### 8.2 Per-Request Context Isolation (Confirmed Correct)

`McpOrgHeaderMiddleware` (`org_header.py:15–34`) uses Python `contextvars.ContextVar`. Each HTTP request in uvicorn's async model gets its own task context. The `token` is reset in `finally`. No cross-request bleed.

`org_request_scope()` and `project_runtime_scope()` provide the per-request org boundary. `RAGApp` is stateless across requests — org context is pushed at call time.

### 8.3 One Structural Risk: `org_id` via Query Parameter

`services/mcp_gateway/org_header.py:21`:
```python
or str(request.query_params.get("org_id") or "").strip()
```

`org_id` can be provided as a URL query parameter. HTTP servers log query parameters by default. If MCP is behind any logging infrastructure (nginx, AWS ALB, Datadog APM), `org_id` values appear in access logs. Move org identification to headers only.

**Fix:** Remove the `request.query_params.get("org_id")` fallback from `org_header.py`. Clients must use `X-Org-Id` header. The header is not logged by most proxies.

---

## 9. Security Headers — Absent from MCP

### 9.1 What REST Has (`api/middleware/security_headers.py:12–31`)

Headers set: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, `Content-Security-Policy: default-src 'none'`, `Strict-Transport-Security` (if HTTPS or `FORCE_HSTS=true`).

MCP stack has no `SecurityHeadersMiddleware`.

### 9.2 Fix

Create `services/mcp_gateway/security_headers.py` mirroring the REST version. Add to `run()` in `server.py`.

---

## 10. MCP Tool Coverage Gap — 91 REST Endpoints, 3 Tools

### 10.1 Enterprise Tool Roadmap

Based on complete read of all `api/routes/org_*.py` files. Groups below list every REST endpoint gap and the recommended MCP tool for each.

#### GROUP A — CRITICAL (Block enterprise delivery)

**org_members — `api/routes/organizations.py:314–383`**

| REST Endpoint | Role Required | Proposed MCP Tool |
|---------------|---------------|-------------------|
| `GET /{org_id}/members` line 372 | `require_org_members_admin` | `list_org_members(org_id)` |
| `POST /{org_id}/members/invite` line 319 | `require_org_members_admin` | `invite_org_member(org_id, email, role)` |
| `PUT /{org_id}/members` line 383 | `require_org_members_admin` | (covered by invite) |

**org_api_keys — `api/routes/org_api_keys.py:53–166`**

| REST Endpoint | Role Required | Proposed MCP Tool |
|---------------|---------------|-------------------|
| `GET /{org_id}/api-keys` line 53 | `require_org_path_admin` | `list_org_api_keys(org_id)` |
| `POST /{org_id}/api-keys` line 66 | `require_org_path_admin` | `create_org_api_key(org_id, label, role, expires_at)` |
| `DELETE /{org_id}/api-keys/{key_id}` line 113 | `require_org_path_admin` | `revoke_org_api_key(org_id, key_id)` |
| `POST /{org_id}/api-keys/{key_id}/rotate` line 133 | `require_org_path_admin` | `rotate_org_api_key(org_id, key_id)` |

**org_security_config — `api/routes/org_security_config.py:42–84`**

| REST Endpoint | Role Required | Proposed MCP Tool |
|---------------|---------------|-------------------|
| `GET /{org_id}/security` line 42 | `require_org_path_reader` | `get_org_security_policy(org_id)` |
| `PATCH /{org_id}/security` line 50 | `require_org_path_admin` | `set_org_security_policy(org_id, ...)` |

**org_sso_config — `api/routes/org_sso_config.py:44–84`**

| REST Endpoint | Role Required | Proposed MCP Tool |
|---------------|---------------|-------------------|
| `GET /{org_id}/sso` line 44 | `require_org_path_reader` | `get_org_sso(org_id)` |
| `PUT /{org_id}/sso` line 52 | `require_org_path_admin` | `configure_org_sso(org_id, provider, ...)` |
| `DELETE /{org_id}/sso` line 76 | `require_org_path_admin` | `delete_org_sso(org_id)` |
| `POST /{org_id}/sso/test` line 84 | `require_org_path_admin` | `test_org_sso(org_id)` |

**org_vector_db — `api/routes/org_vector_db.py:60–136`**

| REST Endpoint | Role Required | Proposed MCP Tool |
|---------------|---------------|-------------------|
| `GET /{org_id}/vector-db` line 60 | `require_org_path_reader` | `list_org_vector_dbs(org_id)` |
| `POST /{org_id}/vector-db/connect` line 68 | `require_org_path_admin` | `connect_org_vector_db(org_id, catalog_id, ...)` |
| `POST /{org_id}/vector-db/byod` line 86 | `require_org_path_admin` | `provision_byod_vector_db(org_id, vendor, ...)` |
| `PATCH /{org_id}/vector-db/{id}/credentials` line 111 | `require_org_path_admin` | `rotate_vector_db_credentials(org_id, catalog_id)` |
| `DELETE /{org_id}/vector-db/{id}` line 136 | `require_org_path_admin` | `disconnect_org_vector_db(org_id, catalog_id)` |

#### GROUP B — HIGH (Enable self-serve operations)

**org_ingest_ops — `api/routes/org_ingest_ops.py:32–83`**

| REST Endpoint | Role Required | Proposed MCP Tool |
|---------------|---------------|-------------------|
| `GET /{org_id}/ingest/ops` line 32 | `require_org_path_admin` | `get_ingest_status(org_id)` |
| `GET /{org_id}/ingest/dlq` line 52 | `require_org_path_admin` | (include in `get_ingest_status`) |
| `POST /{org_id}/ingest/dlq/{job_id}/requeue` line 63 | `require_org_path_admin` | `requeue_ingest_job(org_id, job_id)` |

**org_retrieval_config — `api/routes/org_retrieval_config.py:37–64`**

| REST Endpoint | Role Required | Proposed MCP Tool |
|---------------|---------------|-------------------|
| `GET /{org_id}/retrieval-config` line 37 | `require_org_path_reader` | `get_retrieval_config(org_id)` |
| `PATCH /{org_id}/retrieval-config` line 45 | `require_org_path_settings_admin` | `set_retrieval_config(org_id, ...)` |

**org_model_catalog — `api/routes/org_model_catalog.py:46–95`**

| REST Endpoint | Role Required | Proposed MCP Tool |
|---------------|---------------|-------------------|
| `GET /{org_id}/models/cloud` line 46 | `require_org_path_reader` | `list_org_models(org_id)` |
| `POST /{org_id}/models/connect` line 56 | `require_org_path_admin` | `connect_org_model(org_id, platform_model_id, api_key)` |
| `DELETE /{org_id}/models/{id}` line 95 | `require_org_path_admin` | `disconnect_org_model(org_id, org_model_id)` |

**org lifecycle — `api/routes/organizations.py`**

| REST Endpoint | Role Required | Proposed MCP Tool |
|---------------|---------------|-------------------|
| `POST /{org_id}/start` line 182 | platform admin / org admin | `start_org(org_id)` |
| `POST /{org_id}/stop` line 204 | platform admin / org admin | `stop_org(org_id)` |
| `GET /{org_id}/stats` line 259 | inline check | `get_org_stats(org_id)` |
| `GET /{org_id}/runtime-status` line 217 | inline check | (already partially covered by `get_org_knowledge_base_status`) |

**org_rate_limits — `api/routes/org_rate_limits.py:38–46`**

| REST Endpoint | Role Required | Proposed MCP Tool |
|---------------|---------------|-------------------|
| `GET /{org_id}/rate-limits` line 38 | `require_org_path_reader` | `get_org_rate_limits(org_id)` |
| `PATCH /{org_id}/rate-limits` line 46 | `require_org_path_admin` | `set_org_rate_limits(org_id, ...)` |

#### GROUP C — MEDIUM (Operational completeness)

**org_webhook_config** — `get_org_webhook`, `set_org_webhook`, `test_org_webhook`  
**org_telemetry_config** — `get_org_telemetry`, `set_org_telemetry`  
**org_audit_retention** — `get_org_audit_retention`, `set_org_audit_retention`  
**org_prompt_config** — `get_org_prompt_config`, `set_org_prompt_config`  
**org_connector_catalog** — `list_org_connectors`, `create_org_connector`, `sync_org_connector`

#### What MCP Should NOT Expose

- Platform admin operations (`require_platform_admin`) — never org-delegated
- Org CRUD (create/delete org)
- Feature flags (platform-level)
- Audit log purge (`purge_all_audit_retention`)

---

## 11. User Provisioning Gap — MCP Access is Not Self-Service

### 11.1 What the Code Shows

`api/routes/organizations.py:319–369` — `invite_organization_member()`:
- Requires `require_org_members_admin` — only org admins can invite
- Creates user + org grant in `user_org_grants`
- New users flagged `must_change_password=True`

`api/routes/org_api_keys.py:66–110` — `create_org_api_key()`:
- Requires `require_org_path_admin` — only org admins can create keys
- Keys are org-scoped, **not user-scoped**

`api_keys` table schema (`schema_sql.py:45–72`):
- No `user_id` column
- Keys linked to orgs via `api_key_orgs` junction table
- One key can span multiple orgs with different roles per org

**What a user must do after being invited:**

1. Get invited by an org admin → added to `user_org_grants`
2. Log in → receive JWT token
3. Wait for org admin to create an API key → `POST /api/organizations/{org_id}/api-keys`
4. Receive key secret out-of-band (no automated delivery)
5. Manually copy Cursor/Claude Desktop snippet from connection details page
6. Replace `<SMARTD_API_KEY>` placeholder with actual secret
7. Restart editor

Steps 3–7 are not self-service. No per-user key concept exists in the schema.

### 11.2 Connection Details Flow (What Currently Works)

`api/routes/organizations.py:226–236` — `organization_connection_details()`:
- Accessible to any org member (not admin-only)
- Returns `build_org_connection_details()` from `api/services/org_connection.py`
- Includes `mcp_cursor_snippet`, `mcp_claude_snippet` — BUT with `<SMARTD_API_KEY>` placeholder
- Does not return an actual key; no key generation on demand

`src/local_rag/org/mcp_snippet.py` — snippet generation. Two formats: Cursor (HTTP header auth), Claude Desktop (stdio via `mcp-remote` with env var).

### 11.3 Required Additions

**Per-user API key concept (schema change required):**

Add `user_id UUID REFERENCES users(id)` column to `api_keys` table (nullable, for backward compat). Keys with `user_id` set are personal keys; keys without are org-shared keys. Auto-revoke personal keys on org membership removal.

**Self-service member routes (new REST endpoints):**

```
GET  /api/organizations/{org_id}/my-api-keys           — list own keys (member+)
POST /api/organizations/{org_id}/my-api-keys           — create own key (member+)
DELETE /api/organizations/{org_id}/my-api-keys/{key_id} — revoke own key (member+, owns key)
POST /api/organizations/{org_id}/my-api-keys/{key_id}/rotate — rotate own key (member+, owns key)
```

**Auto-provisioning (optional):** On `invite_organization_member()` success, optionally auto-create a personal API key for the user scoped to that org, and return it in the invite response. The user gets a one-time view of their key immediately.

**MCP new tool:** `get_my_mcp_connection(org_id)` — returns the caller's MCP connection snippet with their actual API key (if JWT-authenticated). This replaces the dashboard copy-paste flow for JWT users.

---

## 12. Infrastructure Gaps

### 12.1 API Key Secret Management

`k8s/mcp-gateway-deployment.yaml:99–103`:
```yaml
- name: SMARTD_API_KEYS
  valueFrom:
    secretKeyRef:
      name: smartd-identity
      key: SMARTD_API_KEYS
```

All org API keys are stored in a single `smartd-identity` K8s secret as a JSON blob. Rotating one org's key requires touching the entire blob and restarting the pod. This is not compatible with per-org key rotation at scale.

**Required:** Move API key management to the Postgres `api_keys` table exclusively (Postgres-backed keys already exist in the schema). The `SMARTD_API_KEYS` env var is a legacy flat-file mechanism. Migration: disable `SMARTD_API_KEYS` after all keys are moved to Postgres, then remove the env var from the deployment.

### 12.2 `*`-Scoped API Keys — Warning Only, Not Blocked

`src/local_rag/security/api_key_registry.py:228–238` — `warn_platform_scoped_api_keys()`:
- Only logs a warning for API keys with `"*"` org scope
- Does not block them
- A `*`-scoped key grants access to every org in the workspace

`assert_api_key_allows_org()` at line 206–221:
- Line 208–209: If `scope is None` → returns silently (no-key dev mode bypass)
- A `*`-scoped key: `"*" in scope` → `assert_api_key_allows_org()` passes for any org

**Required:** `*`-scoped keys must be restricted to platform admin operations only. Org-level tools should require an explicit org-scoped key. Add a check in `validate_tool_org_id()` or in each tool handler: if key scope is `"*"` and caller is not a confirmed platform admin, log a security event.

### 12.3 Network Isolation — MCP Service Has No NetworkPolicy

The MCP K8s deployment has no `NetworkPolicy` resource. The service is exposed cluster-internally to all pods. In a zero-trust cluster, the MCP service should only accept connections from the API service and the ingress controller.

**Required:** Add a `NetworkPolicy` allowing ingress to port 8081 only from pods labeled `app: smartd-api` and the ingress controller namespace.

### 12.4 K8s Deployment Has Only 1 Replica

`k8s/mcp-gateway-deployment.yaml:20` — `replicas: 1`. No HPA. For enterprise use, MCP needs a minimum of 2 replicas with HPA based on CPU utilization. A single replica means any pod restart causes complete MCP unavailability.

---

## 13. Operational Observability Gaps

### 13.1 No Correlation ID in MCP

REST stack has `CorrelationIdMiddleware` (`api/middleware/correlation_id.py`). MCP has no equivalent. MCP tool call logs cannot be correlated to REST API calls or Postgres audit entries.

### 13.2 No HTTP Request Logging in MCP

REST stack has `RequestLoggingMiddleware` (`api/middleware/request_log.py`) — logs method, path, status, duration. MCP only logs within tool handlers via `log.info()`. No structured HTTP-level logging.

### 13.3 Single Flat-File Retrieval Audit

`retrieval_audit.jsonl` — per-org or per-deployment flat file. Not queryable at scale. Not indexed. No org-level export. Fix: replace with Postgres `data_audit_log` writes (Section 6).

---

## 14. Implementation Priority

### Phase 1 — Security Blockers (Implement Before Any Production Use)

| # | Change | File | Risk Removed |
|---|--------|------|--------------|
| 1 | Bind `org_roles` in `McpApiKeyMiddleware` | `auth.py:42,46` | RBAC context always missing |
| 2 | Add bearer token / JWT auth branch | `auth.py` | JWT users locked out; denylist bypass |
| 3 | Add JTI denylist check in JWT branch | `auth.py` | Session revocation bypass |
| 4 | Add `must_change_password` check in JWT branch | `auth.py` | Policy bypass |
| 5 | Add `mfa_enrollment_required` check in JWT branch | `auth.py` | MFA mandate bypass |
| 6 | Remove `_org_directory_section()` from session instructions | `server.py:47–66` | Org enumeration |
| 7 | Remove `org_id` query param from `McpOrgHeaderMiddleware` | `org_header.py:21` | org_id in access logs |

### Phase 2 — Compliance

| # | Change | File | Risk Removed |
|---|--------|------|--------------|
| 8 | Add `require_org_reader()` to `search_org_knowledge` | `server.py:202+` | No role enforcement |
| 9 | Add `require_org_reader()` to `get_org_knowledge_base_status` | `server.py:323+` | No role enforcement |
| 10 | Add `audit_log()` calls to all 3 tools | `server.py:270,357,171` | No Postgres audit trail |
| 11 | Add `McpRateLimitMiddleware` | New file + `server.py` | No rate limiting |
| 12 | Add `MCP_TOOL` policy kind | `rate_limit/policy.py` | Required for #11 |

### Phase 3 — Security Headers and Observability

| # | Change | File |
|---|--------|------|
| 13 | Add `McpSecurityHeadersMiddleware` | New file + `server.py` |
| 14 | Add `CorrelationIdMiddleware` to MCP stack | `server.py:run()` |
| 15 | Add `RequestLoggingMiddleware` to MCP stack | `server.py:run()` |

### Phase 4 — Provisioning and Self-Service

| # | Change | Scope |
|---|--------|-------|
| 16 | Add `user_id` column to `api_keys` table | Schema migration |
| 17 | Add member self-service API key routes | New REST routes |
| 18 | Add `get_my_mcp_connection()` MCP tool | `server.py` |
| 19 | Auto-provision personal key on org join | `invite_organization_member()` |

### Phase 5 — New Tool Buildout (Group A first, then B, then C)

See Section 10. All new tools must call the appropriate `require_org_*()` dependency before executing. Use the existing `org_request_scope()` context manager for org-scoped operations.

### Phase 6 — Infrastructure

| # | Change |
|---|--------|
| 20 | Migrate from `SMARTD_API_KEYS` env var to Postgres-only key storage |
| 21 | Block or restrict `*`-scoped API keys from org-level MCP tools |
| 22 | Add `NetworkPolicy` for MCP service |
| 23 | Set `replicas: 2`, add HPA |

---

## 15. Summary of All Confirmed Gaps

| Gap | Severity | Evidence | Phase |
|-----|----------|----------|-------|
| JWT users cannot authenticate to MCP | CRITICAL | `auth.py` — no bearer handling | 1 |
| Token revocation (JTI denylist) not checked | CRITICAL | `auth.py` — no `is_access_token_jti_denied()` | 1 |
| Password change policy bypass | CRITICAL | `auth.py` — no snapshot check | 1 |
| MFA enrollment policy bypass | CRITICAL | `auth.py` — no MFA check | 1 |
| Org enumeration via session instructions | CRITICAL | `server.py:47–66` — all orgs baked in at startup | 1 |
| `org_roles` not bound → no role context | HIGH | `auth.py:42` — missing `bind_request_api_key_org_roles` | 1 |
| No `require_org_reader()` in search tool | HIGH | `server.py:202` — `validate_tool_org_id` only | 2 |
| No `require_org_reader()` in status tool | HIGH | `server.py:323` — same gap | 2 |
| No rate limiting on any MCP endpoint | HIGH | `rate_limit.py:31` — explicitly excludes `/mcp` paths | 2 |
| No Postgres audit log from MCP | HIGH | `server.py:262–270` — flat file only | 2 |
| `org_id` leaks via query parameter to access logs | MEDIUM | `org_header.py:21` — `query_params.get("org_id")` | 1 |
| No security headers middleware | MEDIUM | `server.py:370–380` — only 2 middlewares | 3 |
| No correlation ID / request logging | LOW | `server.py:370–380` — no observability middleware | 3 |
| MCP access not self-service for org members | HIGH | `api_keys` schema — no `user_id` column | 4 |
| `*`-scoped keys warned but not blocked | MEDIUM | `api_key_registry.py:228–238` — warn only | 6 |
| Single replica — no HA | MEDIUM | `mcp-gateway-deployment.yaml:20` — `replicas: 1` | 6 |
| No NetworkPolicy for MCP service | MEDIUM | Missing K8s resource | 6 |
| 88 REST endpoints with no MCP equivalent | HIGH | All `api/routes/org_*.py` files — 3 tools vs 91 endpoints | 5 |

---

## 16. Implementation Status

### Phases 0–6 (original plan) — Complete

| Phase | Scope | Status |
|-------|--------|--------|
| 0 | Hygiene and stale references | Done |
| 1 | Dual JWT+API-key auth, org_roles binding, header-only X-Org-Id | Done |
| 2 | MCP RBAC adapter, Postgres audit_log, MCP_TOOL rate limiting | Done |
| 3 | Security headers, correlation ID, request logging middleware | Done |
| 4 | `user_id` on api_keys, my-api-keys routes, `get_my_mcp_connection` | Done |
| 5A–5C | Groups A/B/C MCP tools (45 tools total) | Done |
| 6 | Platform `*` key block on org MCP tools, NetworkPolicy, HA replicas/HPA, MCP Postgres keys | Done |

### Post-plan follow-ups (Phases 7–10) — Complete

| Phase | Scope | Status |
|-------|--------|--------|
| 7 | Env → Postgres API key migration; remove `SMARTD_API_KEYS` from API/worker K8s manifests; Postgres-only registry when `PROJECT_STORE=postgres` | Done |
| 8 | Postgres-only `log_retrieval_event`; `GET /api/logs/audit` from `data_audit_log`; `GET /api/organizations/{org_id}/audit-events` | Done |
| 9 | Shared `assert_org_scoped_api_key` kernel guard; REST enforcement in `assert_caller_may_access_org` | Done |
| 10 | `provision_mcp_key` defaults to `true` on org member invite | Done |

### Operational note

Run `.\scripts\sonar\run-scan.ps1` after local changes to sync the SonarQube CE dashboard.
