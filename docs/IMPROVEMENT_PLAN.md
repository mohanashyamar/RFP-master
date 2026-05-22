# RFP / local_rag — Meticulous Improvement Plan

> **Document purpose:** Ground-truth findings from full-codebase static analysis (292 Python files) — security, runtime bugs, config drift, and test gaps across **api**, **kernel**, **apps**, and **tests**.  
> **Audience:** Any developer or agent continuing this work. Read the problem and steps for each ID before editing.  
> **Order of execution:** P0 → P1 → P2 → P3. Never skip a priority tier to ship a lower one.  
> Last updated: 2026-05-21  
> **Execution tracker (verify each ID before fixing):** [IMPROVEMENT_IMPLEMENTATION.md](./IMPROVEMENT_IMPLEMENTATION.md) · Agent protocol: [IMPROVEMENT_AGENTS.md](../IMPROVEMENT_AGENTS.md)  
> **Related (kernel-only, may overlap):** [FRAMEWORK_DEEP_ANALYSIS.md](./FRAMEWORK_DEEP_ANALYSIS.md) · [FRAMEWORK_IMPLEMENTATION.md](./FRAMEWORK_IMPLEMENTATION.md)

---

## Table of Contents

1. [Legend](#legend)
2. [P0 — Blocking Fixes](#p0--blocking-fixes) (P0-01 … P0-09)
3. [P1 — High Priority Fixes](#p1--high-priority-fixes) (P1-01 … P1-07)
4. [P2 — Medium Priority Fixes](#p2--medium-priority-fixes) (P2-01 … P2-12)
5. [P3 — Technical Debt and Test Coverage](#p3--technical-debt-and-test-coverage) (P3-01 … P3-06)
6. [Appendix: Validation Checklist](#appendix-validation-checklist)

---

## Legend

| Symbol | Meaning |
|--------|---------|
| 🔴 P0 | **Blocking** — data corruption, security vulnerability, or wrong-object bugs. Fix before any production deployment. |
| 🟠 P1 | **High** — breaks a contract, silently ignores config, or exposes credentials. Fix in the next sprint. |
| 🟡 P2 | **Medium** — degraded behaviour under realistic load or edge cases. Fix before GA release. |
| 🟢 P3 | **Low** — technical debt, test coverage, and hardened resilience. Fix before v2 milestone. |

---

## P0 — Blocking Fixes

---

### P0-01 · Timing Attack in API Key Middleware

**File:** `api/middleware/api_key.py` · **Line:** 28  
**Severity:** 🔴 Security — allows brute-force enumeration of the API key one character at a time.

**Problem:**
```python
# CURRENT — vulnerable to timing side-channel
if key != expected_key:
    raise HTTPException(status_code=401)
```
Python's `!=` short-circuits on the first differing byte. An attacker can measure response latency to recover the key byte-by-byte with ~256 × key_length requests.

**Fix — replace with constant-time comparison:**
```python
import hmac

# FIXED
if not hmac.compare_digest(key.encode(), expected_key.encode()):
    raise HTTPException(status_code=401, detail="Unauthorized")
```

**Steps:**
1. Open `api/middleware/api_key.py`.
2. Add `import hmac` at the top (it is a stdlib module, no new dependency).
3. Replace the `!=` comparison on line 28 with the `hmac.compare_digest()` call above.
4. Verify: run `pytest tests/ -k "api_key"` — existing tests must stay green.

---

### P0-02 · Incomplete `SearchResponse` on Empty Knowledge Base

**File:** `api/routes/search.py` · **Line:** 47  
**Severity:** 🔴 Runtime — clients receive a partially-constructed response object that fails Pydantic validation.

**Problem:**
```python
# CURRENT — returns before populating required fields
if status().chunk_count == 0:
    return SearchResponse(results=[])  # missing status, message
```
`SearchResponse` has `status: str` and `message: str` as required fields. Returning it without them causes a 500 in the serialization layer.

**Fix:**
```python
if status().chunk_count == 0:
    return SearchResponse(
        results=[],
        status="empty_kb",
        message="Knowledge base is empty. Run ingest first.",
    )
```

**Steps:**
1. Open `api/routes/search.py`.
2. Locate the early-return block around line 47.
3. Add `status` and `message` keyword arguments as shown above.
4. Verify by calling `GET /api/search?q=anything` against an empty collection — should get HTTP 200 with `status: "empty_kb"`, not a 500.

---

### P0-03 · `HTTPException(detail=dict)` — FastAPI Cannot Serialize It

**Files:**  
- `api/routes/projects.py` · **Line:** 276  
- `api/routes/builder.py` · **Line:** 228

**Severity:** 🔴 Runtime — FastAPI's default JSON encoder calls `str()` on the detail field when it cannot serialize a dict, producing `"{'key': 'value'}"` (Python repr, not JSON). Some FastAPI versions raise a 500 instead.

**Problem:**
```python
# CURRENT
raise HTTPException(status_code=400, detail={"error": "...", "field": "..."})
```

**Fix — serialize to string before raising:**
```python
import json

raise HTTPException(
    status_code=400,
    detail=json.dumps({"error": "...", "field": "..."}),
)
```
Or, if the intent is to pass structured errors, use a custom exception handler at the app level and raise `RequestValidationError` instead of `HTTPException`. For now the simplest safe fix is `json.dumps()`.

**Steps:**
1. Open `api/routes/projects.py`, find line 276.
2. Wrap the dict in `json.dumps(...)`.
3. Repeat for `api/routes/builder.py` line 228.
4. Add `import json` at the top of each file if not present.
5. Test by triggering the validation path — HTTP response body must be valid JSON.

---

### P0-04 · Non-Atomic Job State Update (Race Condition in Ingest Runtime)

**File:** `api/ingest_runtime.py` · **Lines:** 82–89  
**Severity:** 🔴 Data — concurrent ingest triggers can interleave job state writes, producing phantom `"running"` states that never clear.

**Problem:**
```python
# CURRENT — multi-step update is not atomic
_job["status"] = "running"
_job["started_at"] = now()
_job["progress"] = 0
_job["error"] = None
```
Any thread reading `_job` between any two of these lines sees an inconsistent intermediate state.

**Fix — wrap the entire block in a lock:**
```python
import threading
_job_lock = threading.Lock()   # add near the top of the file, next to _job definition

# In the update function:
with _job_lock:
    _job["status"] = "running"
    _job["started_at"] = now()
    _job["progress"] = 0
    _job["error"] = None
```
Apply the same lock around every other multi-field `_job` mutation in the file (search for `_job["` and wrap each multi-assignment block).

**Steps:**
1. Open `api/ingest_runtime.py`.
2. Add `_job_lock = threading.Lock()` near the `_job = {}` declaration.
3. Wrap every block that writes more than one `_job` key inside `with _job_lock:`.
4. For read paths that need a consistent snapshot, wrap those reads in `with _job_lock:` too (or take a shallow copy inside the lock and read outside).

---

### P0-05 · Hardcoded `OpenAICompatLLM` Ignores `llm_provider` Config

**File:** `src/local_rag/core/context_builder.py` · **Line:** 37  
**Severity:** 🔴 Functional — switching `LLM_PROVIDER=anthropic` (or any other value) has zero effect. The Anthropic provider is never instantiated.

**Problem:**
```python
# CURRENT — always OpenAI regardless of config
llm=OpenAICompatLLM()
```

**Fix — use the provider factory:**
```python
from local_rag.providers.llm.factory import build_llm_provider   # verify this path exists

# In the context builder:
llm = build_llm_provider(config.models.llm_provider)
```
If no factory exists yet, create `src/local_rag/providers/llm/factory.py`:
```python
from local_rag.providers.llm.openai_compat import OpenAICompatLLM
from local_rag.providers.llm.anthropic import AnthropicLLM

_REGISTRY = {
    "openai": OpenAICompatLLM,
    "openai_compat": OpenAICompatLLM,
    "anthropic": AnthropicLLM,
}

def build_llm_provider(provider_name: str):
    cls = _REGISTRY.get(provider_name)
    if cls is None:
        raise ValueError(f"Unknown LLM provider: {provider_name!r}. Valid: {list(_REGISTRY)}")
    return cls()
```

**Steps:**
1. Open `src/local_rag/core/context_builder.py`.
2. Check if a provider factory already exists anywhere under `src/local_rag/providers/`.
3. If it does, wire `context_builder.py` to call it. If it does not, create `src/local_rag/providers/llm/factory.py` as shown.
4. Replace the hardcoded `OpenAICompatLLM()` on line 37 with `build_llm_provider(config.models.llm_provider)`.
5. Test by setting `LLM_PROVIDER=anthropic` in `.env` and verifying a `AnthropicLLM` instance is created.

---

### P0-06 · Wrong Object in Vectorstore Exception Handler

**File:** `src/local_rag/vectorstore.py` · **Line:** 290  
**Severity:** 🔴 Data — when Chroma returns a stale handle error, the reload call goes to a deprecated proxy object (`db`), not to `self`. The exception path silently fails to reload.

**Problem:**
```python
# CURRENT — calls .load() on a deprecated proxy, not the live manager
except Exception:
    db.load()   # db is _DeprecatedDbProxy, not self
```

**Fix:**
```python
except Exception:
    self.load()   # reload using the correct live manager instance
```

**Steps:**
1. Open `src/local_rag/vectorstore.py`.
2. Go to line 290 (search for `db.load()` inside an `except` block).
3. Replace `db.load()` with `self.load()`.
4. Search the entire file for any other `db.load()` calls inside `except` blocks and apply the same fix.
5. Add a log line before the call: `log.warning("Chroma stale handle — reloading vectorstore")` so it is observable in production.

---

### P0-07 · `user` Argument Passed Twice to `generate_async()`

**Files:**  
- `src/local_rag/providers/llm/anthropic.py` · **Line:** 23  
- `src/local_rag/providers/llm/openai_compat.py` · **Line:** 20

**Severity:** 🔴 Runtime — Python raises `TypeError: got multiple values for argument 'user'` at call time, causing every LLM generation request to crash.

**Problem:**
```python
# CURRENT — user passed as positional arg AND as keyword arg
await generate_async(prompt, context, user, user=user_id)
```

**Fix:** Remove the duplicate. Determine which of the two `user` values is the correct one (likely the keyword form `user=user_id`) and keep only that:
```python
await generate_async(prompt, context, user=user_id)
```

**Steps:**
1. Open `src/local_rag/providers/llm/anthropic.py`, line 23.
2. Remove the positional `user` argument from the call.
3. Repeat for `src/local_rag/providers/llm/openai_compat.py`, line 20.
4. Run a quick test generating text via each provider to confirm no `TypeError`.

---

### P0-08 · Logic Error in MCP Bootstrap Condition

**File:** `apps/test/mcp_server.py` · **Line:** 23  
**Severity:** 🔴 Functional — the bootstrap check uses `and` where `or` is needed. The server starts even when neither `is_ready()` nor `bootstrap()` succeeds.

**Problem:**
```python
# CURRENT — wrong: only exits if BOTH conditions are False simultaneously
if not is_ready() and not bootstrap():
    sys.exit(1)
```
With `and`: exits only when `is_ready()=False AND bootstrap()=False`.  
With `or` (correct): exits when `is_ready()=False OR bootstrap()=False` — i.e., at least one failure.

**Fix:**
```python
if not is_ready() or not bootstrap():
    sys.exit(1)
```

**Steps:**
1. Open `apps/test/mcp_server.py`, line 23.
2. Replace `and` with `or`.
3. Verify: simulate a failed bootstrap by pointing to a non-existent model path — server must exit with code 1.

---

### P0-09 · Hardcoded Dev Encryption Key for BM25 Index

**File:** `src/local_rag/index/bm25_store.py` · **Line:** 45  
**Severity:** 🔴 Security — if `RFP_DB_ENCRYPTION_KEY` env var is not set, a static string `"rfp-bm25-index-dev-key"` is used as the AES key. Any operator running without the env var gets silently unencrypted BM25 data in production.

**Problem:**
```python
# CURRENT — silent fallback to dev key
key = os.environ.get("RFP_DB_ENCRYPTION_KEY", "rfp-bm25-index-dev-key")
```

**Fix — fail loudly in production, only allow default in explicit dev mode:**
```python
import os

_DEFAULT_DEV_KEY = "rfp-bm25-index-dev-key"
_ENV_DEV_MODE = os.environ.get("LOCAL_RAG_DEV_MODE", "").lower() in ("1", "true", "yes")

key = os.environ.get("RFP_DB_ENCRYPTION_KEY")
if not key:
    if _ENV_DEV_MODE:
        key = _DEFAULT_DEV_KEY
        log.warning("BM25 index: using dev encryption key — DO NOT use in production")
    else:
        raise RuntimeError(
            "RFP_DB_ENCRYPTION_KEY is not set. "
            "Set it to a 32-byte base64 key, or set LOCAL_RAG_DEV_MODE=1 for local dev."
        )
```

**Steps:**
1. Open `src/local_rag/index/bm25_store.py`, line 45.
2. Replace the single-line env fetch with the guard above.
3. Update `.env.example` (if it exists) to document `RFP_DB_ENCRYPTION_KEY`.
4. Update `docs/CONFIGURATION.md` under the security section.
5. Add `LOCAL_RAG_DEV_MODE=1` to the local development setup instructions so dev environments continue to work.

---

## P1 — High Priority Fixes

---

### P1-01 · All Protocol Contracts Missing `@runtime_checkable`

**Files:** Every file in `src/local_rag/contracts/`:
- `chunker.py`, `embedding.py`, `enricher.py`, `expander.py`, `formatter.py`
- `llm.py`, `parser.py`, `reranker.py`, `sparse_index.py`, `vector_store.py`

**Severity:** 🟠 Architectural — calling `isinstance(obj, SomeProtocol)` on any of these raises `TypeError: Protocols with non-method members don't support issubclass()`. The entire plugin validation system silently fails.

**Problem:**
```python
# CURRENT — missing decorator on all 9+ contracts
class EmbeddingProvider(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...
```

**Fix — add `@runtime_checkable` to every Protocol class:**
```python
from typing import Protocol, runtime_checkable

@runtime_checkable
class EmbeddingProvider(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...
```

**Steps:**
1. Open each file in `src/local_rag/contracts/`.
2. Ensure `runtime_checkable` is imported: `from typing import Protocol, runtime_checkable`.
3. Add `@runtime_checkable` decorator directly above each `class ... (Protocol):` declaration.
4. After editing all 10 files, run:
   ```python
   from local_rag.contracts.embedding import EmbeddingProvider
   class Fake:
       def embed(self, texts): return []
   assert isinstance(Fake(), EmbeddingProvider)  # must not raise
   ```
5. Add a `tests/test_contracts_runtime_checkable.py` that imports every contract and asserts `isinstance()` works.

---

### P1-02 · Gemini API Key Passed in URL Query Parameter

**File:** `src/local_rag/cloud/embeddings/gemini.py` · **Lines:** 18–19  
**Severity:** 🟠 Security — API keys in URLs are logged by every proxy, CDN, load balancer, and browser history. They are also sent in `Referer` headers. This key leaks.

**Problem:**
```python
# CURRENT — key in URL
url = f"https://generativelanguage.googleapis.com/v1/models/{model}:embedContent?key={api_key}"
resp = httpx.post(url, json=payload)
```

**Fix — move key to Authorization header (Google's recommended approach):**
```python
url = f"https://generativelanguage.googleapis.com/v1/models/{model}:embedContent"
resp = httpx.post(
    url,
    headers={"x-goog-api-key": api_key},   # Google's preferred header
    json=payload,
)
```

**Steps:**
1. Open `src/local_rag/cloud/embeddings/gemini.py`.
2. Remove `?key={api_key}` from the URL string.
3. Add `headers={"x-goog-api-key": api_key}` to the `httpx.post()` call.
4. Test with a live Gemini API key — embeddings must still return correctly.
5. Rotate any Gemini API key that was deployed with the old code (it was visible in server logs).

---

### P1-03 · Config Default Mismatches Between `settings_schema.py` and `runtime_config/sync.py`

**File A:** `src/local_rag/settings_schema.py` · **Lines:** 52, 82  
**File B:** `src/local_rag/runtime_config/sync.py` · corresponding defaults

**Severity:** 🟠 Functional — the UI reads from `settings_schema.py` to display defaults. The backend uses `runtime_config/sync.py`. They disagree, so what the user sees is not what the backend uses.

**Known mismatches:**

| Setting | `settings_schema.py` default | `runtime_config/sync.py` default |
|---------|------------------------------|----------------------------------|
| `INGEST_CHUNK_OVERLAP_TOKENS` | `"50"` | `64` |
| `MCP_REQUIRE_LOCAL_INFERENCE` | `"false"` | `True` |

**Fix — make one file the single source of truth:**

Option A (recommended): Remove hardcoded defaults from `runtime_config/sync.py` and read them from `settings_schema.py`:
```python
# In runtime_config/sync.py — import schema defaults instead of re-declaring them
from local_rag.settings_schema import SETTINGS_SCHEMA

def _default(key: str):
    for item in SETTINGS_SCHEMA:
        if item["key"] == key:
            return item["default"]
    raise KeyError(key)
```

Option B (simpler): Manually align the two files. For each mismatch, pick the semantically correct value and update both files to match.

**Steps (Option B — safe, immediate):**
1. Open `src/local_rag/settings_schema.py`.
2. Line 52: Change `INGEST_CHUNK_OVERLAP_TOKENS` default from `"50"` to `"64"`.
3. Line 82: Change `MCP_REQUIRE_LOCAL_INFERENCE` default from `"false"` to `"true"`.
4. Open `src/local_rag/runtime_config/sync.py` and verify those two match.
5. Search for any other keys defined in both files and compare them — fix all mismatches found.

---

### P1-04 · `AttributeError` in Template Registry When `general-qa` Template Is Missing

**File:** `src/local_rag/generation/template_registry.py` · **Line:** 164  
**Severity:** 🟠 Runtime — if `general-qa.yaml` is absent from the templates directory, `registry.get("general-qa")` returns `None`, and the next line raises `AttributeError: 'NoneType' object has no attribute 'answer_system'`.

**Problem:**
```python
# CURRENT — unguarded attribute access on potentially-None value
general = registry.get("general-qa")
answer = general.answer_system   # AttributeError if general is None
```

**Fix:**
```python
general = registry.get("general-qa")
if general is None:
    raise RuntimeError(
        "Required template 'general-qa' not found in templates directory. "
        "Ensure templates/general-qa.yaml is present."
    )
answer = general.answer_system
```

**Steps:**
1. Open `src/local_rag/generation/template_registry.py`, line 164.
2. Add the guard as shown above.
3. Also audit lines around 164 for any other `.get()` calls whose return values are used without None-checks, and add guards to those too.
4. Verify by temporarily renaming `general-qa.yaml` — the error must be a clear `RuntimeError`, not a cryptic `AttributeError`.

---

### P1-05 · CORS Allows Wildcard Origin in Production

**File:** `src/local_rag/adapters/fastapi/factory.py` · **Line:** 86  
**Severity:** 🟠 Security — `allow_origins=["*"]` allows any website to make credentialed cross-origin requests to the API.

**Problem:**
```python
# CURRENT
app.add_middleware(CORSMiddleware, allow_origins=["*"], ...)
```

**Fix — read allowed origins from config:**
```python
import os

_cors_origins_raw = os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:3001")
_cors_origins = [o.strip() for o in _cors_origins_raw.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

**Steps:**
1. Open `src/local_rag/adapters/fastapi/factory.py`.
2. Replace the `allow_origins=["*"]` value with the config-driven list as shown.
3. Add `CORS_ALLOWED_ORIGINS` to `.env.example` with the local dev defaults.
4. Document in `docs/CONFIGURATION.md`.

---

### P1-06 · Product Ingest Route Has No Upload Size Limit

**File:** `api/routes/ingest.py`  
**Severity:** 🟠 Security / Stability — the bench ingest route caps uploads at 100 MB; the product route has no limit. A single malicious or accidental large upload can exhaust server memory.

**Fix — add a `MAX_UPLOAD_SIZE` guard at the top of the ingest handler:**
```python
import os

MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", str(100 * 1024 * 1024)))  # 100 MB

# In the upload handler, after receiving file bytes:
if len(file_bytes) > MAX_UPLOAD_BYTES:
    raise HTTPException(
        status_code=413,
        detail=f"File too large. Maximum allowed: {MAX_UPLOAD_BYTES // (1024*1024)} MB.",
    )
```

**Steps:**
1. Open `api/routes/ingest.py`.
2. Locate the file upload handler function.
3. After reading the file content into memory, add the size check above.
4. Also add a Starlette `LimitUploadSize` middleware in `api/main.py` as a second layer of defence:
   ```python
   from starlette.middleware.base import BaseHTTPMiddleware
   # or use app.add_middleware(LimitUploadSize, max_bytes=MAX_UPLOAD_BYTES) if available
   ```
5. Add `MAX_UPLOAD_BYTES` to `.env.example`.

---

### P1-07 · API Docs (`/docs`, `/redoc`) Exposed in Production

**File:** `api/middleware/api_key.py` · **Line:** 12  
**Severity:** 🟠 Security — API schema is accessible to unauthenticated requests in any environment.

**Problem:**
```python
# CURRENT — always exempt
_EXEMPT_PATHS = {"/docs", "/redoc", "/openapi.json", "/health"}
```

**Fix — conditionally exempt docs only in dev mode:**
```python
import os

_DEV_MODE = os.environ.get("LOCAL_RAG_DEV_MODE", "").lower() in ("1", "true", "yes")

_EXEMPT_PATHS = {"/health"}
if _DEV_MODE:
    _EXEMPT_PATHS |= {"/docs", "/redoc", "/openapi.json"}
```

Alternatively, disable `/docs` entirely in production by passing `docs_url=None, redoc_url=None` to the `FastAPI()` constructor when not in dev mode.

**Steps:**
1. Open `api/middleware/api_key.py`.
2. Apply the conditional exemption as shown.
3. Open `api/main.py` (or wherever the `FastAPI()` app is created).
4. Add `docs_url=None if not _DEV_MODE else "/docs"` and the same for `redoc_url`.

---

## P2 — Medium Priority Fixes

---

### P2-01 · LLM Response Cache Has No Eviction Policy

**File:** `src/local_rag/generation/cache.py`  
**Severity:** 🟡 Stability — `_pipeline_cache` grows unbounded. Under load, it will exhaust memory.

**Fix — add an LRU cache with a configurable max size:**
```python
from functools import lru_cache
import os

_CACHE_MAX_SIZE = int(os.environ.get("LLM_CACHE_MAX_SIZE", "256"))

# If the cache is a plain dict, replace it with:
from collections import OrderedDict

class LRUCache:
    def __init__(self, maxsize: int = 256):
        self._cache: OrderedDict = OrderedDict()
        self._maxsize = maxsize

    def get(self, key, default=None):
        if key not in self._cache:
            return default
        self._cache.move_to_end(key)
        return self._cache[key]

    def set(self, key, value):
        self._cache[key] = value
        self._cache.move_to_end(key)
        if len(self._cache) > self._maxsize:
            self._cache.popitem(last=False)

_pipeline_cache = LRUCache(maxsize=_CACHE_MAX_SIZE)
```

**Steps:**
1. Open `src/local_rag/generation/cache.py`.
2. Identify the type of `_pipeline_cache` (likely a `dict`).
3. Replace it with the `LRUCache` class above, or use `cachetools.LRUCache` if `cachetools` is already a dependency.
4. Update any code that reads/writes the cache to use `.get()` / `.set()`.
5. Add `LLM_CACHE_MAX_SIZE` to `.env.example`.

---

### P2-02 · Dead Preset Feature in Config Builder

**File:** `src/local_rag/core/config_builder.py` · **Line:** 162  
**Severity:** 🟡 Maintainability — a preset is parsed from the manifest but its values are never applied to the config object. This confuses developers who set a preset and observe no effect.

**Fix:** Either implement it or remove it:
- **Implement:** After parsing the preset name, look it up in `TemplateRegistry` or a `presets.yaml` file and merge the preset values into the config object.
- **Remove (safer now):** Delete the preset parsing lines and the `preset` field from the manifest schema. Add a `# TODO:` comment if the feature is planned.

**Steps (Remove path):**
1. Open `src/local_rag/core/config_builder.py`.
2. Find line 162 and the surrounding preset block.
3. Remove the block entirely.
4. Search for `preset` in the manifest schema and remove that field definition.
5. If the manifest YAML files reference `preset:`, remove those lines too.
6. Open `docs/FRAMEWORK.md` and remove any mention of the preset feature.

---

### P2-03 · `max_output_tokens` Hardcoded — Ignores Config

**File:** `src/local_rag/generation/config.py` · **Line:** 21  
**Severity:** 🟡 Functional — `LLM_MAX_OUTPUT_TOKENS` env var exists in `settings_schema.py` but is never read. Every generation call uses the hardcoded value.

**Problem:**
```python
# CURRENT
max_output_tokens: int = 512   # hardcoded
```

**Fix:**
```python
import os

max_output_tokens: int = int(os.environ.get("LLM_MAX_OUTPUT_TOKENS", "512"))
```

**Steps:**
1. Open `src/local_rag/generation/config.py`, line 21.
2. Replace the literal `512` with the env-var read as shown.
3. Verify `LLM_MAX_OUTPUT_TOKENS` is in `settings_schema.py` and has a sensible default.

---

### P2-04 · `compile_xml_context()` Ignores Profile — Always Uses RFP Formatter

**File:** `src/local_rag/formatting/xml_delimited.py` · **Line:** 69  
**Severity:** 🟡 Functional — other profiles (e.g., general-qa) get the RFP XML format regardless of their formatter preference.

**Problem:**
```python
# CURRENT — always uses the singleton RFP formatter
def compile_xml_context(results) -> str:
    return _RFP_FORMATTER.format(results)
```

**Fix — add an optional `profile_id` parameter:**
```python
def compile_xml_context(results, *, profile_id: str | None = None) -> str:
    formatter = _get_formatter_for_profile(profile_id)
    return formatter.format(results)

def _get_formatter_for_profile(profile_id: str | None):
    if profile_id is None or profile_id == "rfp":
        return _RFP_FORMATTER
    # Look up in registry; fall back to RFP formatter if not found
    from local_rag.formatting.registry import get_formatter
    return get_formatter(profile_id) or _RFP_FORMATTER
```

**Steps:**
1. Open `src/local_rag/formatting/xml_delimited.py`.
2. Add the `profile_id` optional parameter.
3. Update all callers of `compile_xml_context()` to pass `profile_id` where the profile is known (e.g., `mcp_server.py`, `engine.py`).
4. If a formatter registry does not yet exist, this can be deferred — just add the parameter signature now so callers can opt in without a breaking change.

---

### P2-05 · Path Traversal Risk in Prompt File Loading

**File:** `src/local_rag/generation/prompts.py` · **Line:** 39  
**Severity:** 🟡 Security — `project_id` from user input is used directly to construct a file path. A value like `../../etc/passwd` would traverse outside the intended directory.

**Problem:**
```python
# CURRENT — unvalidated project_id in path
prompt_path = PROMPTS_DIR / project_id / "system.txt"
```

**Fix — sanitize by taking only the final path component:**
```python
from pathlib import PurePosixPath

safe_id = PurePosixPath(project_id).name   # strips all directory components
if not safe_id or safe_id != project_id:
    raise ValueError(f"Invalid project_id: {project_id!r}")
prompt_path = PROMPTS_DIR / safe_id / "system.txt"
```

**Steps:**
1. Open `src/local_rag/generation/prompts.py`, line 39.
2. Add the sanitization step above before constructing `prompt_path`.
3. Also validate that `safe_id` matches `[a-zA-Z0-9_-]+` only (reject dots and slashes).
4. Add a unit test: assert that `project_id = "../../etc"` raises `ValueError`.

---

### P2-06 · Blocking LLM Call in Document Enricher Has No Timeout

**File:** `src/local_rag/ingest/doc_enricher.py` · **Lines:** 87–102  
**Severity:** 🟡 Stability — one slow or hung LLM response blocks the entire ingest worker process indefinitely.

**Fix — add asyncio timeout:**
```python
import asyncio

ENRICHMENT_TIMEOUT_S = float(os.environ.get("ENRICHMENT_TIMEOUT_S", "30"))

try:
    result = await asyncio.wait_for(
        llm.generate_async(prompt, max_tokens=256),
        timeout=ENRICHMENT_TIMEOUT_S,
    )
except asyncio.TimeoutError:
    log.warning(f"LLM enrichment timed out after {ENRICHMENT_TIMEOUT_S}s — skipping for {source_name}")
    result = None
```

Also read `max_tokens` from config instead of hardcoding 256:
```python
max_tokens = int(os.environ.get("ENRICHMENT_MAX_TOKENS", "256"))
```

**Steps:**
1. Open `src/local_rag/ingest/doc_enricher.py`.
2. Locate the LLM call block (lines 87–102).
3. Wrap the `await` call in `asyncio.wait_for()` with the timeout.
4. Add `ENRICHMENT_TIMEOUT_S` and `ENRICHMENT_MAX_TOKENS` to `.env.example`.

---

### P2-07 · Retrieval Audit Log Rotation Called on Every Event

**File:** `src/local_rag/retrieval_audit.py` · **Line:** 59  
**Severity:** 🟡 Performance — `rotate_retrieval_audit_log()` is called for every single search query. While the rotation check may be cheap (a file stat), it is unnecessary per-event overhead.

**Fix — use a time-gated or count-gated check:**
```python
import threading
import time

_rotation_lock = threading.Lock()
_last_rotation_check: float = 0.0
_ROTATION_CHECK_INTERVAL_S = 300.0   # check at most once per 5 minutes

def _maybe_rotate():
    global _last_rotation_check
    now = time.monotonic()
    if now - _last_rotation_check < _ROTATION_CHECK_INTERVAL_S:
        return
    with _rotation_lock:
        if now - _last_rotation_check < _ROTATION_CHECK_INTERVAL_S:
            return
        _last_rotation_check = now
    rotate_retrieval_audit_log()
```

Replace the inline `rotate_retrieval_audit_log()` call on line 59 with `_maybe_rotate()`.

---

### P2-08 · CrossEncoder Reranker `is_ready()` Has Broken Logic

**File:** `src/local_rag/providers/reranker/cross_encoder.py` · **Lines:** 31–32  
**Severity:** 🟡 Functional — the `is_ready()` check returns the wrong value, causing the engine to think the reranker is unavailable even when the model is loaded.

**Steps:**
1. Open `src/local_rag/providers/reranker/cross_encoder.py`.
2. Read the `is_ready()` method (lines 31–32).
3. Verify: the method should return `True` if and only if the underlying model object is not `None` and is loaded.
4. Fix the conditional to match that semantics. Common mistake: `return self._model is not None` vs `return not self._model` — remove the unintended negation.

---

### P2-09 · Replace `os._exit()` With Graceful Restart Signal

**File:** `api/routes/config.py` · **Line:** 182  
**Severity:** 🟡 Stability — `os._exit(3)` terminates the Python process immediately, bypassing all `finally` blocks, context managers, open file handles, and database flush operations. Data loss is possible.

**Fix — use a proper shutdown signal:**
```python
import signal
import os

# Instead of os._exit(3):
log.info("Config change requires restart — sending SIGTERM")
os.kill(os.getpid(), signal.SIGTERM)
```

If the process manager (systemd, Docker, etc.) is expected to restart on exit code 3, use:
```python
import atexit
_restart_on_exit = False

def _set_restart():
    global _restart_on_exit
    _restart_on_exit = True

@atexit.register
def _on_exit():
    if _restart_on_exit:
        sys.exit(3)   # sys.exit() runs cleanup; process manager sees code 3

# In the route handler:
_set_restart()
signal.raise_signal(signal.SIGTERM)
```

---

### P2-10 · MCP Server Needs Additional Tools for Real-World RFP Use

**File:** `apps/rfp/mcp_server.py`  
**Severity:** 🟡 Functional — the server currently only has 3 tools. For RFP filling workflows, at minimum these are needed:

**Tool 1 — `list_rfp_sections(rfp_text: str) -> str`**  
Parses RFP text and returns identified sections/questions as structured JSON, so the LLM can decide which to answer.

**Tool 2 — `fill_rfp_section(section: str, context_query: str) -> str`**  
Combines knowledge-base search with a structured generation prompt to fill one RFP section at a time.

**Tool 3 — `describe_knowledge_base() -> str`**  
Returns a human-readable description of what topics are in the KB (distinct sources, tags, date range), helping the LLM decide if a query is answerable.

**Implementation pattern (add below existing tools in `mcp_server.py`):**
```python
@mcp.tool()
def describe_knowledge_base() -> str:
    """Describe the content and scope of the knowledge base."""
    kb = _engine.status()
    if not kb.ready:
        return f"[ERROR] {kb.message}"
    if kb.chunk_count == 0:
        return "[EMPTY] Knowledge base has no indexed documents."
    return (
        f"Knowledge Base Summary:\n"
        f"  Indexed chunks   : {kb.chunk_count}\n"
        f"  Unique documents : {len(kb.source_files)}\n"
        f"  Topics covered   : (run search_rfp_knowledge to find specific topics)\n"
        f"  Documents:\n" +
        "\n".join(f"    - {src}" for src in kb.source_files)
    )
```

---

### P2-11 · Reranker Model Write Not Protected by Lock

**File:** `src/local_rag/reranker.py` · **Lines:** 18–20  
**Severity:** 🟡 Thread Safety — `_ce_model` is a module-level singleton. If two threads call the load path simultaneously (e.g., two concurrent requests during lazy initialization), both attempt to write `_ce_model` at the same time.

**Fix:**
```python
import threading
_model_lock = threading.Lock()

def _get_model():
    global _ce_model
    if _ce_model is not None:
        return _ce_model
    with _model_lock:
        if _ce_model is not None:   # double-checked locking
            return _ce_model
        _ce_model = _load_cross_encoder()
    return _ce_model
```

---

### P2-12 · Hardcoded Adapter Import Path Breaks Custom Deployments

**File:** `src/local_rag/adapters/fastapi/factory.py` · **Line:** 82  
**Severity:** 🟡 Portability — the string `"api.middleware.api_key.ApiKeyMiddleware"` is hardcoded. If the API package is renamed or the project is embedded as a library, the import fails with `ImportError` at startup.

**Fix — make it configurable:**
```python
import os
import importlib

_MIDDLEWARE_CLASS_PATH = os.environ.get(
    "API_KEY_MIDDLEWARE_CLASS",
    "api.middleware.api_key.ApiKeyMiddleware",
)

def _load_middleware_class(dotted_path: str):
    module_path, class_name = dotted_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)
```

---

## P3 — Technical Debt and Test Coverage

---

### P3-01 · End-to-End Integration Test (Real Chroma, Real Ingest, Real Retrieve)

**Current state:** All tests mock the vectorstore, embedding model, and reranker. Zero tests verify the actual data flow.

**Create:** `tests/integration/test_e2e_ingest_retrieve.py`

```python
"""
End-to-end test: ingest a real document → retrieve a relevant passage.
Requires: ChromaDB accessible, a real embedding model (or a tiny offline one).
Skip if LOCAL_RAG_DEV_MODE != 1.
"""
import os
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("LOCAL_RAG_DEV_MODE") != "1",
    reason="E2E tests require LOCAL_RAG_DEV_MODE=1 and a real embedding model",
)

def test_ingest_then_retrieve(tmp_path):
    # 1. Write a test document
    doc = tmp_path / "test.txt"
    doc.write_text("Our company offers 24/7 customer support via phone and email.")

    # 2. Ingest it
    from local_rag.ingest.pipeline import run_ingest
    run_ingest(source_dir=tmp_path, reset=True)

    # 3. Retrieve
    from local_rag.engine import RetrievalEngine
    engine = RetrievalEngine.from_env()
    engine.bootstrap()
    outcome = engine.search(query="Do you offer customer support?", max_results=3)

    assert outcome.status == "ok"
    assert len(outcome.results) >= 1
    assert "support" in outcome.results[0].text.lower()
```

---

### P3-02 · Protocol Conformance Tests (Real Implementations)

**Create:** `tests/test_protocol_conformance.py`

```python
"""Verify that all built-in provider implementations satisfy their contracts."""
from typing import runtime_checkable
import pytest

def test_openai_compat_llm_satisfies_llm_contract():
    from local_rag.contracts.llm import LLMProvider
    from local_rag.providers.llm.openai_compat import OpenAICompatLLM
    assert isinstance(OpenAICompatLLM(), LLMProvider)

def test_cross_encoder_satisfies_reranker_contract():
    from local_rag.contracts.reranker import Reranker
    from local_rag.providers.reranker.cross_encoder import CrossEncoderReranker
    assert isinstance(CrossEncoderReranker(), Reranker)

# Add one test per contract × built-in implementation.
```

---

### P3-03 · Route Conflict: `/api/projects/models/probe` vs `/api/models/*`

**Files:** `api/routes/projects.py` · **Line:** 363 and `api/routes/models.py`  
**Severity:** 🟢 Correctness — FastAPI routes are matched in registration order. If `/api/models/*` is registered before `/api/projects/models/probe`, the probe endpoint will never be reached.

**Steps:**
1. Open `api/main.py` (or wherever routers are registered).
2. Confirm the registration order of `projects_router` vs `models_router`.
3. If `models_router` is registered first, move `projects_router` earlier, or rename the conflicting route to `/api/projects/model-probe` to eliminate the ambiguity.

---

### P3-04 · Global `_active: RAGContext | None` Has No Thread Safety

**File:** `src/local_rag/core/active_context.py`  
**Severity:** 🟢 Thread Safety — module-level `_active = None` is written by one thread and read by others with no lock. Under CPython's GIL this is practically safe, but it is undefined behaviour and will break under async code or alternative Python runtimes.

**Fix:**
```python
import threading
_active_lock = threading.RLock()
_active: RAGContext | None = None

def set_active(ctx: RAGContext) -> None:
    global _active
    with _active_lock:
        _active = ctx

def get_active() -> RAGContext | None:
    with _active_lock:
        return _active
```

---

### P3-05 · Brittle `chunk_idx = collection.count()` in Incremental Ingest

**File:** `src/local_rag/ingest/incremental.py` · **Line:** 75  
**Severity:** 🟢 Correctness — if two ingest workers run simultaneously (one deletes, one reads count), the base index can be stale, causing duplicate chunk IDs.

**Fix — use a UUID-based chunk ID instead of an integer index:**
```python
import uuid

# Replace:
chunk_idx = collection.count()
# ...
ids.append(f"chunk_{chunk_idx}")
chunk_idx += 1

# With:
ids.append(f"chunk_{uuid.uuid4().hex}")
```
UUIDs are collision-free and require no global counter. The only cost is slightly longer IDs.

---

### P3-06 · `batch_size=10` Hardcoded in `ingest_one_file.py`

**File:** `src/local_rag/ingest/ingest_one_file.py` · **Line:** 62  
**Severity:** 🟢 Configuration — `build_db.py` reads `INGEST_BATCH_SIZE` from config but `ingest_one_file.py` ignores it.

**Fix:**
```python
import os
batch_size = int(os.environ.get("INGEST_BATCH_SIZE", "10"))
```

---

## Appendix: Validation Checklist

After completing all P0 and P1 items, run this validation checklist before merging:

```
[ ] API key auth cannot be brute-forced (test with timing measurement)
[ ] SearchResponse always has status + message fields
[ ] HTTPException detail fields are always valid JSON strings
[ ] Setting LLM_PROVIDER=anthropic in .env results in AnthropicLLM being instantiated
[ ] Vectorstore reload on Chroma stale handle calls self.load(), not db.load()
[ ] LLM generation requests do not crash with TypeError about 'user' argument
[ ] MCP test server exits with code 1 when bootstrap fails
[ ] Starting without RFP_DB_ENCRYPTION_KEY fails clearly (not silently uses dev key)
[ ] isinstance(impl, SomeProtocol) works for all contracts/implementations
[ ] Gemini embedding requests send the API key in the header, not the URL
[ ] settings_schema.py and runtime_config/sync.py agree on all default values
[ ] 'general-qa' template missing → RuntimeError with clear message, not AttributeError
[ ] /docs and /redoc return 404 or require auth in non-dev environments
[ ] Product ingest route rejects uploads > 100MB with HTTP 413
```

---

*Plan generated: 2026-05-21. Based on full static analysis of 292 Python files across 8 parallel analysis agents.*