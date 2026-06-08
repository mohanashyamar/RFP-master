# Custom Authentication Plan

## Overview

This document is the canonical design for replacing API-key-only authentication with a
first-party username/password + JWT system. No external identity provider (IdP) is used.

The entire existing authorization stack — org-scope isolation, admin guards, MCP service
accounts — is preserved without modification. The only change to the runtime is teaching
`ApiKeyMiddleware` to also accept a `Bearer` token and populate the same `ContextVar` that
every downstream check already reads.

---

## Current Auth Architecture (source of truth)

### Call chain today

```
HTTP Request
  └─ ApiKeyMiddleware  (api/middleware/api_key.py)
       ├─ _exempt_paths()          skip health / metrics / dev docs
       ├─ load_scoped_api_keys()   env SMARTD_API_KEYS  OR  Postgres api_keys table
       ├─ authenticate_api_key_with_registry()
       └─ bind_request_api_key_scope(frozenset)   → ContextVar  _request_scope

  └─ Route handler
       ├─ resolve_authorized_org_id()    FastAPI Depends
       │    └─ assert_caller_may_access_org()
       │         └─ assert_api_key_allows_org()   reads _request_scope
       └─ require_admin()                checks "*" in _request_scope
```

### Key files

| File | Role |
|---|---|
| `api/middleware/api_key.py` | Gate — validates key, calls `bind_request_api_key_scope` |
| `src/local_rag/security/api_key_registry.py` | `_request_scope` ContextVar; `bind_request_api_key_scope`; `assert_api_key_allows_org` |
| `api/deps/admin.py` | `require_admin()` — checks `"*" in scope` |
| `api/deps/api_key_scope.py` | `assert_caller_may_access_org()` — wraps isolation error → HTTP 403 |
| `api/deps/org_scope.py` | `resolve_authorized_org_id()` — extracts + checks org from header/query |
| `src/local_rag/org/isolation.py` | `assert_org_id`, `assert_project_in_org`, `assert_node_in_org` |
| `src/local_rag/security/postgres_api_keys.py` | DB-backed key CRUD when `PROJECT_STORE=postgres` |
| `src/local_rag/security/api_key_cache.py` | 30 s in-process TTL cache over Postgres key table |
| `src/local_rag/security/api_key_hash.py` | `hash_api_key_secret()` — SHA-256, never stores plaintext |
| `src/local_rag/db/postgres.py` | Shared psycopg connection pool; `is_postgres_store_enabled()` |
| `src/local_rag/db/schema_sql.py` | DDL constants — `api_keys`, `workspace_manifest`, `workspace_nodes`, `projects` |
| `alembic/versions/001_initial_manifest_schema.py` | Migration 001 — creates the manifest/platform tables |

### API key scope model

```
frozenset({"*"})               →  platform admin — unrestricted
frozenset({"org-a", "org-b"}) →  tenant key — only those org IDs
None                           →  dev-mode bypass (all isolation skipped, logged as warning)
```

Sources (priority order within `load_scoped_api_keys`):

1. `SMARTD_API_KEYS` env var — JSON `{"secret": ["org-a"]}` or `{"secret": "*"}`
2. Postgres `api_keys` table (when `PROJECT_STORE=postgres` + `DATABASE_URL` set)
3. `SMARTD_API_KEY` env var — legacy single admin key

### Existing Postgres schema (migration 001)

```sql
workspace_manifest  (id=1 singleton, manifest JSONB)
workspace_nodes     (id, type, display_name, parent_id, sort_order, project_id, org_id, ...)
projects            (project_id, manifest JSONB, version, updated_at)
metadata_stale_projects (project_id)
api_keys            (id, key_hash TEXT UNIQUE, org_scope JSONB, label, created_at)
```

`api_keys.key_hash` is `SHA-256(plaintext_key)`. Plaintext is never persisted.

---

## What Changes

The scope-binding contract is unchanged. We add one new way to populate `_request_scope`:
a verified JWT whose claims carry the user's org grants.

### The one-line summary

> Before: `X-API-Key` → registry lookup → `bind_request_api_key_scope(scope)`
> After:  `Authorization: Bearer <jwt>` → decode → `bind_request_api_key_scope(scope)`
>         `X-API-Key` path unchanged, still works in parallel

---

## New Database Tables — Migration 002

File: `alembic/versions/002_identity_schema.py`

```sql
CREATE TABLE users (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email            TEXT UNIQUE NOT NULL,
    password_hash    TEXT NOT NULL,          -- argon2id; never plaintext
    display_name     TEXT,
    is_active        BOOLEAN NOT NULL DEFAULT true,
    is_platform_admin BOOLEAN NOT NULL DEFAULT false,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE user_org_grants (
    user_id  UUID REFERENCES users(id) ON DELETE CASCADE,
    org_id   TEXT NOT NULL,                  -- matches workspace organization.id
    PRIMARY KEY (user_id, org_id)
);

CREATE INDEX idx_user_org_grants_user_id ON user_org_grants (user_id);
```

### Design rationale

- `org_id` is a plain `TEXT` that mirrors the string keys in `workspace.yaml` /
  `workspace_manifest`. No foreign key to workspace tables — workspace orgs can be
  created/deleted independently of identity.
- `is_platform_admin` maps directly to `frozenset({"*"})` scope; no separate roles table
  needed for the initial cut.
- No refresh token table in this cut. Access tokens expire (`JWT_EXPIRE_MINUTES`); re-login
  is the recovery path. Add a `refresh_tokens` table later if session lifetime matters.
- No email-verification or password-reset columns. Add when email infrastructure is in place.

DDL constants added to `src/local_rag/db/schema_sql.py` alongside the existing tables.

---

## New Source Files

### `src/local_rag/security/password.py`

Thin wrapper around `argon2-cffi`.

```python
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_ph = PasswordHasher()          # default params: time=3, memory=65536, parallelism=4

def hash_password(plain: str) -> str:
    return _ph.hash(plain.strip())

def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, plain.strip())
    except VerifyMismatchError:
        return False
```

### `src/local_rag/security/jwt_auth.py`

```python
# Reads JWT_SECRET_KEY (required), JWT_EXPIRE_MINUTES (default 60), JWT_ALGORITHM (default HS256)

@dataclass(frozen=True)
class UserClaims:
    user_id: str
    org_grants: frozenset[str]   # frozenset({"*"}) for platform admin
    is_platform_admin: bool

def create_access_token(user_id: str, org_grants: list[str], is_platform_admin: bool) -> str: ...
def decode_access_token(token: str) -> UserClaims | None: ...  # returns None on any error
```

JWT payload shape:

```json
{
  "sub": "<user_id UUID>",
  "org_grants": ["org-a", "org-b"],   // or ["*"] for platform admin
  "adm": true,                         // is_platform_admin shorthand
  "exp": 1234567890
}
```

### `src/local_rag/security/user_store.py`

Postgres helpers; only called from auth routes and the seed script.

```python
@dataclass(frozen=True)
class User:
    id: str
    email: str
    display_name: str | None
    is_active: bool
    is_platform_admin: bool
    password_hash: str          # never sent over the wire

def create_user(email, plain_password, *, display_name=None, is_platform_admin=False) -> User: ...
def get_user_by_email(email) -> User | None: ...
def get_user_org_grants(user_id: str) -> list[str]: ...
def set_user_org_grants(user_id: str, org_ids: list[str]) -> None: ...
```

`create_user` calls `hash_password(plain_password)` before inserting; plaintext never touches
the database.

### `api/routes/auth.py`

Three endpoints, all prefixed `/api/auth`.

#### `POST /api/auth/login`

Public. No API key or JWT required (added to `_exempt_paths()`).

Request:
```json
{ "email": "user@example.com", "password": "..." }
```

Response `200`:
```json
{ "access_token": "<jwt>", "token_type": "bearer", "expires_in": 3600 }
```

Errors: `401` invalid credentials, `403` account inactive.

Logic:
1. `get_user_by_email(email)` — constant-time comparison via argon2 even on miss
2. `verify_password(plain, user.password_hash)`
3. `get_user_org_grants(user.id)`
4. `create_access_token(user.id, grants, user.is_platform_admin)`

#### `POST /api/auth/register`

**Admin-gated** — requires either a valid admin API key (`X-API-Key`) or a JWT from a
`is_platform_admin` user. Uses the existing `require_admin()` FastAPI dependency.

Request:
```json
{
  "email": "...",
  "password": "...",
  "display_name": "...",
  "is_platform_admin": false,
  "org_grants": ["org-a"]
}
```

Response `201`:
```json
{ "user_id": "<uuid>", "email": "..." }
```

#### `GET /api/auth/me`

Requires a valid JWT in `Authorization: Bearer <token>`.

Response `200`:
```json
{
  "user_id": "...",
  "email": "...",
  "display_name": "...",
  "is_platform_admin": false,
  "org_grants": ["org-a"]
}
```

Implemented by decoding the token and fetching `get_user_org_grants(user_id)` live (not from
token cache) so revocation via `is_active=false` is reflected on the next call.

---

## Modified Files

### `api/middleware/api_key.py` — add JWT branch (~20 lines)

The middleware gains a second resolution path before the existing API key path:

```python
# --- new JWT branch ---
bearer = _resolve_bearer_token(request.headers)
if bearer:
    claims = decode_access_token(bearer)
    if claims is None:
        return JSONResponse(status_code=401, content={"detail": "Invalid or expired token."})
    scope = frozenset({"*"}) if claims.is_platform_admin else claims.org_grants
    bind_request_api_key_scope(scope)
    try:
        return await call_next(request)
    finally:
        bind_request_api_key_scope(None)

# --- existing API key branch (unchanged) ---
provided = resolve_api_key_from_headers(request.headers)
...
```

Helper added to the same file:
```python
def _resolve_bearer_token(headers) -> str:
    raw = str(headers.get("Authorization") or "").strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip()
    return ""
```

`_exempt_paths()` gains `/api/auth/login` and `/api/auth/register` so the middleware does not
intercept the login endpoint.

No other file in the middleware or deps layer changes.

### `src/local_rag/db/schema_sql.py` — add two DDL constants

```python
USERS_TABLE = """
CREATE TABLE IF NOT EXISTS users (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email            TEXT UNIQUE NOT NULL,
    password_hash    TEXT NOT NULL,
    display_name     TEXT,
    is_active        BOOLEAN NOT NULL DEFAULT true,
    is_platform_admin BOOLEAN NOT NULL DEFAULT false,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

USER_ORG_GRANTS_TABLE = """
CREATE TABLE IF NOT EXISTS user_org_grants (
    user_id  UUID REFERENCES users(id) ON DELETE CASCADE,
    org_id   TEXT NOT NULL,
    PRIMARY KEY (user_id, org_id)
)
"""

USER_ORG_GRANTS_INDEX = """
CREATE INDEX IF NOT EXISTS idx_user_org_grants_user_id ON user_org_grants (user_id)
"""
```

These constants are used by both `002_identity_schema.py` (Alembic) and `ensure_schema()`
(legacy bootstrap path in `postgres.py`).

### `api/main.py` — register auth router

```python
from api.routes import auth          # one new import
...
app = create_api_app(
    ...
    routers=[
        auth.router,                 # added; order does not matter
        v1.router,
        ...
    ],
)
```

---

## Seed Script

`scripts/create_admin.py` — one-shot CLI for bootstrapping the first platform admin.

```
python scripts/create_admin.py --email admin@example.com --password "..."
```

Requires `PROJECT_STORE=postgres` and `DATABASE_URL` to be set. Idempotent: if the email
already exists it prints a warning and exits without error.

---

## Environment Variables

Synced from [`env/compose.defaults.env`](../../env/compose.defaults.env) via `scripts/sync_env.py`
(dev, CI, and production builds use the same keys). Production secret generation and bootstrap:
[`docs/auth/SECRETS.md`](SECRETS.md).

| Variable | Required | Default (dev sync) | Purpose |
|---|---|---|---|
| `PROJECT_STORE` | Yes | `postgres` | Manifest + identity tables |
| `DATABASE_URL` | Yes | compose DSN | Postgres connection |
| `JWT_SECRET_KEY` | Yes | set in `.env` (never in git) | HMAC signing key; minimum 32 chars |
| `JWT_ACCESS_EXPIRE_MINUTES` | No | `15` | Access token lifetime |
| `JWT_REFRESH_EXPIRE_DAYS` | No | `7` | Refresh token lifetime |
| `AUTH_LOGIN_RATE_LIMIT_ENABLED` | No | `1` | Login brute-force limiter |
| First admin | — | `scripts/create_admin.py` | Never `BOOTSTRAP_ADMIN_*` — see [`SECRETS.md`](SECRETS.md) |

`SMARTD_API_KEYS` / `SMARTD_API_KEY` remain for **MCP and automation only** — the browser UI
never receives proxy-injected API keys; humans authenticate with JWT at `#/login`.

---

## What Does NOT Change

| Component | Why untouched |
|---|---|
| `bind_request_api_key_scope` / `assert_api_key_allows_org` | JWT populates the same ContextVar |
| `require_admin()` in `api/deps/admin.py` | Still checks `"*" in scope` |
| `resolve_authorized_org_id` / `assert_caller_may_access_org` | Same dependency chain |
| All org isolation checks in `src/local_rag/org/isolation.py` | Unchanged |
| `api_keys` table and `SMARTD_API_KEYS` env | MCP, automation, service accounts keep using keys |
| Alembic migration 001 | Not touched |
| Rate limiting, request logging, CORS | Unchanged; CORS already allows `Authorization` header |
| YAML fallback mode (no Postgres) | JWT auth requires Postgres; YAML mode stays key-only |

CORS in `factory.py` already includes `"Authorization"` in `allow_headers`, so no CORS change.

---

## Complete File Change Summary

```
NEW   alembic/versions/002_identity_schema.py
NEW   src/local_rag/security/password.py
NEW   src/local_rag/security/jwt_auth.py
NEW   src/local_rag/security/user_store.py
NEW   api/routes/auth.py
NEW   scripts/create_admin.py

EDIT  src/local_rag/db/schema_sql.py        add USERS_TABLE, USER_ORG_GRANTS_TABLE, USER_ORG_GRANTS_INDEX
EDIT  api/middleware/api_key.py              add JWT branch + _resolve_bearer_token (~20 lines)
EDIT  api/main.py                           import + register auth.router
```

All other files in the codebase are untouched.

---

## Implementation Order

Each step has no forward dependencies on later steps.

| Step | File(s) | Verify |
|---|---|---|
| 1 | `002_identity_schema.py` + `schema_sql.py` | `alembic upgrade head` creates `users` and `user_org_grants` |
| 2 | `password.py` | Unit test: `verify_password(plain, hash_password(plain)) == True` |
| 3 | `jwt_auth.py` | Unit test: encode → decode roundtrip; expired token returns `None` |
| 4 | `user_store.py` | Integration test: `create_user` → `get_user_by_email` → `get_user_org_grants` |
| 5 | `auth.py` + `main.py` | `POST /api/auth/login` with valid creds returns JWT; 401 on bad password |
| 6 | `api_key.py` (JWT branch) | Request with `Authorization: Bearer <jwt>` reaches route; org scope correct; `require_admin()` passes for admin user |
| 7 | `scripts/create_admin.py` | Run script → `POST /api/auth/login` → token passes `require_admin()` |

---

## Intentional Scope Exclusions

The following are NOT in this plan. Add them as separate tasks when needed.

- **Password reset / forgot-password flow** — requires email infrastructure
- **Email verification on register** — same dependency
- **Refresh tokens** — add `refresh_tokens` table and `POST /api/auth/refresh` endpoint
- **User management API** — list/deactivate/update users (PATCH/DELETE on `/api/admin/users`)
- **Enterprise SSO (SAML / OIDC)** — requires an IdP or a library like `python-saml`; the JWT
  layer here is the integration point (just populate claims from the SSO assertion instead of
  the password check)
- **Per-org RBAC roles** — `user_org_grants` has only a presence flag today; add a `roles JSONB`
  column when fine-grained permissions inside an org are needed