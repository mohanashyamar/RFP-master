# Complete Logging System Plan

> **Project:** RFP Knowledge Base API  
> **Date:** 2026-05-22  
> **Status:** Implemented (2026-05-22) — tracked in [LOGGING_IMPLEMENTATION.md](./LOGGING_IMPLEMENTATION.md) · agent guide [LOGGING_AGENTS.md](../LOGGING_AGENTS.md)  

---

## Table of Contents

1. [What a Log System Is and Why It Matters](#1-what-a-log-system-is-and-why-it-matters)
2. [Current State — What Already Exists](#2-current-state--what-already-exists)
3. [Architecture Overview](#3-architecture-overview)
4. [Gap Analysis — What Is Missing](#4-gap-analysis--what-is-missing)
5. [Phase 1 — Request ID & HTTP Middleware](#5-phase-1--request-id--http-middleware)
6. [Phase 2 — Global Exception Handler](#6-phase-2--global-exception-handler)
7. [Phase 3 — Consistent Route-Level Logging](#7-phase-3--consistent-route-level-logging)
8. [Phase 4 — Enrich the SSE Log Entry Format](#8-phase-4--enrich-the-sse-log-entry-format)
9. [Phase 5 — Log Management API Endpoints](#9-phase-5--log-management-api-endpoints)
10. [Phase 6 — UI Enhancements](#10-phase-6--ui-enhancements)
11. [File Change Summary](#11-file-change-summary)
12. [Testing Checklist](#12-testing-checklist)
13. [Key Concepts Glossary](#13-key-concepts-glossary)

---

## 1. What a Log System Is and Why It Matters

A **log system** is how a running application records what it is doing, so you can:

- **Debug bugs** — see exactly which code path failed and why
- **Monitor performance** — measure how long each API call takes
- **Trace requests** — follow a single user request through every layer of the app
- **Audit behaviour** — know what was searched, generated, or ingested and when
- **Alert on errors** — get notified when something goes wrong in production

### The five types of log you need

| Type | What it records | Example |
|------|----------------|---------|
| **Application log** | General app events, warnings, errors | `INFO  Engine loaded 4 models` |
| **Request log** | Every HTTP call: method, path, status, latency | `POST /api/generate 200 342ms` |
| **Error log** | Exceptions with full stack traces | `ValueError: config key missing at line 42` |
| **Audit log** | Structured business events (retrieval, ingest) | `{"tool":"search","result_count":5,"top_score":0.91}` |
| **Per-project log** | Isolated log file per knowledge base | `logs/projects/my-kb.log` |

---

## 2. Current State — What Already Exists

The project already has a strong logging foundation. Understanding it first prevents duplicate work.

### 2.1 Core Logger — `src/local_rag/logger.py`

The root logger is named `rfp_system`. Every call to `log.info(...)`, `log.error(...)`, etc. in the codebase goes through this logger.

It has **three output handlers** attached to it:

```
log ("rfp_system")
  ├── RichHandler        → stderr / terminal (coloured, human-readable)
  ├── RotatingFileHandler → logs/app.log (5 MB max, 3 backups kept)
  └── InMemoryLogHandler  → ring buffer (last 500 entries) + SSE fan-out
```

**Ring buffer + SSE fan-out** means: every log entry is also pushed into an in-memory queue that the frontend subscribes to via `/api/logs/stream`. This is how the live `LogPanel` in the UI works.

**Context variables** (`contextvars`) let any piece of code stamp a log entry with extra fields without passing them as arguments:

```python
# Set once at the start of a request:
with log_context(project_id="my-kb", phase="ingest"):
    log.info("Starting parse")   # → file includes "project=my-kb phase=ingest"
    ingest_file(path)             # → all logs inside also get those fields
```

Available context vars:
- `log_project_id` — which knowledge base is being operated on
- `log_phase` — processing stage (e.g. `"ingest"`, `"search"`, `"bench"`)
- `log_component` — subsystem name

### 2.2 Per-Project Log Files — `src/local_rag/logging_config.py`

Provides `attach_project_file_handler(project_id)` which creates:
- `logs/projects/{project_id}.log` (2 MB max, 2 backups)

Used to isolate logs per knowledge base so you can debug one project without noise from others.

### 2.3 Retrieval Audit Log — `src/local_rag/retrieval_audit.py`

A **structured JSONL audit trail** for every retrieval call. Each line is a JSON object:

```json
{"ts":"2026-05-22T09:14:02Z","tool":"hybrid_search","query_sha256_16":"a3f9...","status":"ok","result_count":5,"sources":["doc1.pdf","doc2.pdf"],"top_score":0.9134}
```

- Enabled via `RETRIEVAL_AUDIT_ENABLED=true` env var
- File: `logs/retrieval_audit.jsonl` (5 MB then rotates to `.jsonl.1`)
- Privacy-safe: query is hashed, not stored in plain text

### 2.4 Live Log Streaming — `api/routes/logs.py`

Two endpoints:
- `GET /api/logs/stream` — SSE stream; backfills last 100 entries then pushes live
- `GET /api/logs/audit` — returns last N retrieval audit entries as JSON

### 2.5 UI Log Panel — `ui/src/components/LogPanel.jsx`

A collapsible slide-in panel (right side of screen) that:
- Connects to `/api/logs/stream` via `EventSource`
- Intercepts `console.error` and `console.warn` for frontend logs
- Filters by level (ALL / ERROR / WARN / INFO / DEBUG)
- Filters by phase, project, and free-text search
- Shows a live connection indicator
- Lets you pause, clear, and download logs

### 2.6 Audit Log UI — `ui/src/pages/settings/AuditLogPanel.jsx`

A settings panel that fetches and displays retrieval audit entries.

---

## 3. Architecture Overview

```
HTTP Request
    │
    ▼
┌─────────────────────────────────────────────────────┐
│  FastAPI app  (api/main.py)                         │
│                                                     │
│  CORSMiddleware                                     │
│  ApiKeyMiddleware                                   │
│  [MISSING] RequestLoggingMiddleware  ◄── Phase 1   │
│  [MISSING] Global Exception Handler ◄── Phase 2   │
│                                                     │
│  Route Handlers (api/routes/*.py)                  │
│    ├── generate.py  (has log import)               │
│    ├── ingest.py    (has log import)               │
│    ├── search.py    [MISSING consistent logs] ◄─── Phase 3│
│    ├── rfp.py       [MISSING consistent logs] ◄─── Phase 3│
│    └── ...                                          │
└─────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────┐
│  Logger (src/local_rag/logger.py)                   │
│                                                     │
│  log ("rfp_system")                                 │
│    ├── RichHandler ──────────────────► terminal     │
│    ├── RotatingFileHandler ──────────► logs/app.log │
│    └── InMemoryLogHandler ─────┐                    │
│                                ▼                    │
│                          log_buffer (500)           │
│                          + _subscribers[]           │
└─────────────────────────────────────────────────────┘
                                 │  SSE push
                                 ▼
                    GET /api/logs/stream
                                 │
                                 ▼
                    LogPanel.jsx (browser)
```

---

## 4. Gap Analysis — What Is Missing

| # | Gap | Impact | Priority |
|---|-----|--------|----------|
| G1 | No HTTP request/response middleware | Cannot see which API calls are made, their status, or latency | **Critical** |
| G2 | No `request_id` context variable | Cannot correlate all log lines from a single request | **Critical** |
| G3 | No global exception handler | Unhandled exceptions are not logged with full tracebacks | **High** |
| G4 | No `request_id` field in SSE log entries | UI log panel cannot group lines by request | **Medium** |
| G5 | Inconsistent logging in some route handlers | Silent failures in `search.py`, `rfp.py`, `config.py`, etc. | **High** |
| G6 | No log file management API | Cannot check file sizes, trigger rotation, or download from UI | **Low** |
| G7 | No `latency_ms` field in application logs | Cannot benchmark slow queries from logs alone | **Medium** |

---

## 5. Phase 1 — Request ID & HTTP Middleware

**Goal:** Log every HTTP request automatically — method, path, status code, and how long it took. Assign every request a unique ID so all logs from that request can be found together.

### 5.1 Add `request_id` Context Variable

**File:** `src/local_rag/logger.py`

Add a fourth context variable after the existing three:

```python
# existing
log_project_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("log_project_id", default=None)
log_phase:      contextvars.ContextVar[str | None] = contextvars.ContextVar("log_phase",      default=None)
log_component:  contextvars.ContextVar[str | None] = contextvars.ContextVar("log_component",  default=None)

# NEW — add this line
log_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("log_request_id", default=None)
```

Also extend `ContextInjectingFilter.filter()` so the new field is injected into every `LogRecord`:

```python
class ContextInjectingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.project_id  = log_project_id.get()  or ""
        record.phase       = log_phase.get()        or ""
        record.component   = log_component.get()    or ""
        record.request_id  = log_request_id.get()   or ""   # NEW
        return True
```

And extend `get_log_context()`:

```python
def get_log_context() -> dict[str, str | None]:
    return {
        "project_id": log_project_id.get(),
        "phase":      log_phase.get(),
        "component":  log_component.get(),
        "request_id": log_request_id.get(),  # NEW
    }
```

### 5.2 Create the HTTP Logging Middleware

**New file:** `api/middleware/request_log.py`

```python
"""HTTP request/response logging middleware with request-ID tracing."""

from __future__ import annotations

import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from local_rag.logger import log, log_request_id

# Paths that are too noisy to log every hit (SSE keeps an open connection)
_SKIP_PATHS = {"/api/logs/stream", "/api/health"}


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in _SKIP_PATHS:
            return await call_next(request)

        # Generate a short unique ID for this request (first 8 chars of a UUID4)
        req_id = str(uuid.uuid4())[:8]
        token  = log_request_id.set(req_id)

        start  = time.perf_counter()
        status = 500        # default; overwritten on success
        try:
            response        = await call_next(request)
            status          = response.status_code
            return response
        except Exception:
            log.exception(
                "Unhandled error during %s %s [req=%s]",
                request.method, request.url.path, req_id,
            )
            raise
        finally:
            elapsed_ms = round((time.perf_counter() - start) * 1000)
            level      = "WARNING" if status >= 400 else "INFO"
            getattr(log, level.lower())(
                "%s %s → %d  (%d ms) [req=%s]",
                request.method,
                request.url.path,
                status,
                elapsed_ms,
                req_id,
            )
            log_request_id.reset(token)
```

**What this does, step by step:**
1. Every incoming request gets a random 8-character ID like `a3f9bc12`
2. That ID is stored in `log_request_id` (a contextvar) so every `log.xxx()` call made while handling this request automatically includes it
3. The start time is recorded
4. The request is passed to the actual route handler
5. When the response comes back, latency is calculated and a summary line is logged
6. If anything throws an unhandled exception, it is logged before re-raising
7. The context var is always reset at the end (the `finally` block)

### 5.3 Register the Middleware

**File:** `src/local_rag/adapters/fastapi/factory.py`

In `create_bench_app()`, add the new middleware after `CORSMiddleware`:

```python
from api.middleware.request_log import RequestLoggingMiddleware   # NEW

# existing middleware
application.add_middleware(_load_middleware_class(middleware_path))
application.add_middleware(CORSMiddleware, ...)

# NEW — add after the two existing ones
application.add_middleware(RequestLoggingMiddleware)
```

> **Note on middleware order in FastAPI/Starlette:** Middleware is executed in *reverse* registration order for the request path (last registered = outermost). `RequestLoggingMiddleware` should wrap the route handlers but sit inside `CORSMiddleware`.

### 5.4 Expected log output after Phase 1

```
2026-05-22 09:14:02 [INFO    ] request_log:45 - POST /api/generate → 200  (342 ms) [req=a3f9bc12]
2026-05-22 09:14:02 [INFO    ] engine:88 - Retrieval complete: 5 results [req=a3f9bc12]
2026-05-22 09:14:02 [INFO    ] llm:61 - LLM response generated [req=a3f9bc12]
```

All three lines share `req=a3f9bc12`, so you can `grep "a3f9bc12" logs/app.log` to see the full story.

---

## 6. Phase 2 — Global Exception Handler

**Goal:** Ensure every unhandled exception is captured with its full Python traceback — not just a generic 500 error.

**File:** `src/local_rag/adapters/fastapi/factory.py`

Add an exception handler inside `create_bench_app()`, after the routers are registered:

```python
import traceback as _tb
from fastapi import Request as _Request
from fastapi.responses import JSONResponse as _JSONResponse

@application.exception_handler(Exception)
async def _unhandled_exception_handler(request: _Request, exc: Exception) -> _JSONResponse:
    tb_lines = _tb.format_exception(type(exc), exc, exc.__traceback__)
    tb_str   = "".join(tb_lines).strip()
    log.error(
        "Unhandled exception on %s %s\n%s",
        request.method,
        request.url.path,
        tb_str,
    )
    return _JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Check server logs."},
    )
```

**What this gives you:**
- Every `500 Internal Server Error` now writes a full traceback to `logs/app.log`
- The error appears in the live UI log panel at `ERROR` level (highlighted red)
- The client gets a clean JSON response instead of a raw HTML error page

---

## 7. Phase 3 — Consistent Route-Level Logging

**Goal:** Every route handler should log the key moments of its work so you can trace what happened without guessing.

### 7.1 The Standard Pattern

Every route file should follow this pattern:

```python
from local_rag.logger import log, log_context

@router.post("/search")
async def search(req: SearchRequest):
    with log_context(phase="search"):
        log.info("Search query received: %d chars", len(req.question))
        try:
            results = execute_retrieval(...)
            log.info("Search returned %d results", len(results))
            return results
        except Exception:
            log.exception("Search failed for query: %.60s", req.question)
            raise
```

The key elements:
1. `log_context(phase=...)` — stamps every log in this block with the phase name
2. Log at entry with key input dimensions (not the raw data, which may be sensitive)
3. Log at exit with output dimensions (result count, etc.)
4. `log.exception(...)` inside `except` — this automatically includes the traceback

### 7.2 Route-by-Route Plan

#### `api/routes/search.py`
```python
log.info("Search: q=%d chars, max_results=%d", len(req.question), req.max_results)
# after retrieval:
log.info("Search: returned %d chunks (top score=%.3f)", len(results), top_score)
```

#### `api/routes/generate.py` (already imports `log`)
```python
log.info("Generate: q=%d chars", len(req.question))
# after LLM response:
log.info("Generate: answer=%d chars, sources=%d", len(answer), len(sources))
```

#### `api/routes/rfp.py`
```python
log.info("RFP: processing %d questions", len(req.questions))
# on completion:
log.info("RFP: completed %d/%d questions in %.1fs", done, total, elapsed)
```

#### `api/routes/ingest.py` (already imports `log`)
```python
log.info("Ingest: upload received — %s (%d bytes)", file.filename, file.size)
# job start:
log.info("Ingest: job started, project=%s", project_id)
# job complete (in background task):
log.info("Ingest: job complete — %d docs indexed", doc_count)
```

#### `api/routes/config.py`
```python
log.info("Config: updated key=%s", key)
```

#### `api/routes/projects.py`
```python
log.info("Projects: listing all projects")
log.info("Projects: active project set to %s", project_id)
```

### 7.3 Logging rules to follow everywhere

| Do | Don't |
|----|-------|
| Log counts, sizes, durations | Log raw user queries in plain text |
| Use `log.exception()` in except blocks | Use `print()` for debugging |
| Use `log_context()` to stamp the phase | Hard-code log file paths |
| Log at INFO on success, ERROR on failure | Swallow exceptions silently |

---

## 8. Phase 4 — Enrich the SSE Log Entry Format

**Goal:** Add `request_id` and `latency_ms` to the dict that `InMemoryLogHandler` builds, so the UI log panel can show them.

**File:** `src/local_rag/logger.py` — `InMemoryLogHandler.emit()`

Current entry shape:
```python
entry = {
    "time":    "09:14:02",
    "level":   "INFO",
    "module":  "engine",
    "message": "...",
    "source":  "API",
    # optional: "project_id", "phase"
}
```

Updated entry shape (add two optional fields):
```python
entry = {
    "time":       "09:14:02",
    "level":      "INFO",
    "module":     "engine",
    "message":    "...",
    "source":     "API",
    # optional existing
    "project_id": "my-kb",
    "phase":      "search",
    # NEW optional fields
    "request_id": "a3f9bc12",   # present when inside a request
    "lineno":     88,            # source line number for easier debugging
}
```

Change in `InMemoryLogHandler.emit()`:

```python
req_id = getattr(record, "request_id", None) or log_request_id.get()
if req_id:
    entry["request_id"] = req_id

# Add line number (already on every LogRecord)
entry["lineno"] = record.lineno
```

**UI impact:** The `LogPanel.jsx` component can then group log lines by `request_id` or show it as a small badge alongside the module name. No UI change is required in Phase 4 — it enriches the data; Phase 6 adds the UI.

---

## 9. Phase 5 — Log Management API Endpoints

**Goal:** Add utility endpoints to manage and inspect log files without needing server access.

**File:** `api/routes/logs.py` (extend the existing router)

### 9.1 `GET /api/logs/status` — Log file health

Returns file sizes, last-modified time, and rotation status:

```python
@router.get("/status")
async def get_log_status() -> dict:
    """Return sizes and metadata for all active log files."""
    files = {}
    for label, path in [
        ("app",   LOG_FILE),
        ("audit", _audit_path()),
    ]:
        p = Path(path)
        if p.is_file():
            stat = p.stat()
            files[label] = {
                "path":         str(p),
                "size_bytes":   stat.st_size,
                "size_human":   _human_size(stat.st_size),
                "modified":     datetime.fromtimestamp(stat.st_mtime).isoformat(),
            }
        else:
            files[label] = {"exists": False}
    return {
        "files":        files,
        "buffer_count": len(log_buffer),
        "subscribers":  len(_subscribers),
    }
```

### 9.2 `POST /api/logs/rotate` — Force rotation

Useful before a long ingest job or after a production incident:

```python
@router.post("/rotate")
async def rotate_logs() -> dict:
    """Rotate app.log and retrieval_audit.jsonl immediately."""
    from local_rag.logger import _file_handler
    from local_rag.retrieval_audit import rotate_retrieval_audit_log

    _file_handler.doRollover()
    audit_rotated = rotate_retrieval_audit_log(max_bytes=0)  # force
    log.info("Manual log rotation triggered via API")
    return {"app_log_rotated": True, "audit_log_rotated": audit_rotated}
```

### 9.3 `GET /api/logs/tail?lines=200` — Read recent log file contents

Lets the UI (or a developer) fetch raw log lines directly:

```python
@router.get("/tail")
async def tail_log(lines: int = 200) -> dict:
    """Return the last N lines of logs/app.log."""
    lines = max(1, min(lines, 2000))
    p = Path(LOG_FILE)
    if not p.is_file():
        return {"lines": []}
    all_lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    return {"lines": all_lines[-lines:], "total": len(all_lines)}
```

### 9.4 Helper function

```python
def _human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
```

---

## 10. Phase 6 — UI Enhancements

**Goal:** Surface the new data in the existing UI components. The `LogPanel.jsx` already exists and works — these are targeted additions only.

### 10.1 Show `request_id` in LogLine

**File:** `ui/src/components/LogPanel.jsx`

In the `LogLine` component, add a small badge after the module name:

```jsx
{entry.request_id && (
  <span
    className="flex-shrink-0 text-[10px] text-slate-600 font-mono"
    title={`Request ID: ${entry.request_id}`}
  >
    #{entry.request_id}
  </span>
)}
```

### 10.2 Log Status Widget

**New file:** `ui/src/components/LogStatus.jsx`

A small widget (can go on the Settings page or Dashboard) showing:
- App log file size and last modified time
- How many live subscribers are connected
- A "Rotate logs" button that calls `POST /api/logs/rotate`

```jsx
export default function LogStatus() {
  const [status, setStatus] = useState(null)

  useEffect(() => {
    fetch('/api/logs/status')
      .then(r => r.json())
      .then(setStatus)
  }, [])

  const rotate = () =>
    fetch('/api/logs/rotate', { method: 'POST' })
      .then(() => window.location.reload())

  if (!status) return <span className="text-xs text-slate-500">Loading log status…</span>

  return (
    <div className="text-xs text-slate-400 space-y-1">
      <p>app.log — {status.files.app?.size_human ?? 'not found'}</p>
      <p>audit.jsonl — {status.files.audit?.size_human ?? 'not found'}</p>
      <p>{status.subscribers} live subscriber(s)</p>
      <button
        onClick={rotate}
        className="mt-1 px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 text-slate-200"
      >
        Rotate logs now
      </button>
    </div>
  )
}
```

### 10.3 Filter by `request_id` in LogPanel

**File:** `ui/src/components/LogPanel.jsx`

Add a `requestFilter` state and a filter input alongside the existing text search:

```jsx
const [requestFilter, setRequestFilter] = useState('')

// In the filtered computation:
const filtered = logs.filter(e => {
  if (requestFilter && e.request_id !== requestFilter) return false
  // ... existing filters
})
```

Add a small input below the search box:
```jsx
<input
  type="text"
  value={requestFilter}
  onChange={e => setRequestFilter(e.target.value)}
  placeholder="Filter by request ID…"
  className="w-full text-xs bg-slate-800 text-slate-200 border border-slate-600 rounded px-2 py-1"
/>
```

---

## 11. File Change Summary

| File | Change type | Phase |
|------|-------------|-------|
| `src/local_rag/logger.py` | Extend — add `log_request_id` contextvar, update `ContextInjectingFilter`, update `InMemoryLogHandler.emit()`, update `get_log_context()` | 1, 4 |
| `api/middleware/request_log.py` | **New file** — `RequestLoggingMiddleware` | 1 |
| `src/local_rag/adapters/fastapi/factory.py` | Extend — register `RequestLoggingMiddleware`, add global exception handler | 1, 2 |
| `api/routes/generate.py` | Extend — add structured log calls | 3 |
| `api/routes/ingest.py` | Extend — add structured log calls | 3 |
| `api/routes/search.py` | Extend — add `log` import and log calls | 3 |
| `api/routes/rfp.py` | Extend — add `log` import and log calls | 3 |
| `api/routes/config.py` | Extend — add `log` import and log calls | 3 |
| `api/routes/projects.py` | Extend — add `log` import and log calls | 3 |
| `api/routes/logs.py` | Extend — add `/status`, `/rotate`, `/tail` endpoints | 5 |
| `ui/src/components/LogPanel.jsx` | Extend — show `request_id` badge, add request filter input | 6 |
| `ui/src/components/LogStatus.jsx` | **New file** — log file status widget | 6 |

**Total: 12 files changed, 2 new files created.**

---

## 12. Testing Checklist

Work through this list after each phase to confirm it works.

### Phase 1 — Middleware
- [ ] Start the API (`uvicorn api.main:app`)
- [ ] Send any request: `curl http://localhost:8000/api/health`
- [ ] Open `logs/app.log` — you should see a line like `GET /api/health → 200  (12 ms) [req=a3f9bc12]`
- [ ] Send a `/api/generate` request and search `logs/app.log` for the same `req=` ID — confirm multiple log lines share it

### Phase 2 — Exception Handler
- [ ] Temporarily add `raise ValueError("test error")` to the top of any route handler
- [ ] Call that route — confirm `logs/app.log` has a full Python traceback at ERROR level
- [ ] Confirm the HTTP response is `{"detail": "Internal server error."}` (not an HTML page)
- [ ] Remove the test raise

### Phase 3 — Route Logging
- [ ] Call `/api/search` — confirm INFO lines appear in log panel for query receipt and result count
- [ ] Call `/api/ingest` to upload a file — confirm INFO lines for upload receipt and job start
- [ ] Call `/api/rfp` — confirm INFO lines for question count received

### Phase 4 — SSE Entry Enrichment
- [ ] Open the UI, open the log panel
- [ ] Send a request — confirm log lines in the panel show a `#a3f9bc12` request ID badge

### Phase 5 — Log Management
- [ ] `GET /api/logs/status` — confirm it returns file sizes and subscriber count
- [ ] `GET /api/logs/tail?lines=50` — confirm it returns the last 50 lines from `logs/app.log`
- [ ] `POST /api/logs/rotate` — confirm `logs/app.log.1` is created

### Phase 6 — UI
- [ ] Open Settings page — confirm `LogStatus` widget shows correct file sizes
- [ ] In LogPanel, type a request ID into the filter — confirm only matching lines are shown

---

## 13. Key Concepts Glossary

**RotatingFileHandler** — A Python logging handler that writes to a file and automatically creates a backup (`app.log.1`, `app.log.2`, etc.) when the file exceeds a size limit. Prevents log files from growing forever.

**SSE (Server-Sent Events)** — A browser technology where the client opens one persistent HTTP connection and the server pushes data as it becomes available. Used here so the browser sees new log entries in real time without polling.

**Context Variable (contextvar)** — A Python standard-library feature (`contextvars.ContextVar`) that stores a value scoped to the current execution context (e.g., the current async task). Used here so `log.info("...")` automatically includes the current `request_id` without passing it as a parameter.

**Middleware** — Code that runs for every request *before* it reaches a route handler and *after* the handler returns a response. Used here to log every HTTP call in one place rather than adding log statements to every route.

**Ring buffer (`collections.deque(maxlen=500)`)** — A list that automatically discards the oldest entry when it exceeds its maximum size. Used here to keep the last 500 log entries in memory for backfilling new SSE subscribers.

**JSONL (JSON Lines)** — A file format where each line is a valid JSON object. Used for the retrieval audit log because it is easy to append to and easy to parse line by line.

**Request ID** — A random short string generated once per HTTP request. Stamped on every log line produced while handling that request. Makes it possible to filter a log file to see everything that happened during one specific call.