# Century Agent — Implementation Plan

> **What this builds:** A strictly bounded LLM agent whose backing model is selected from the UI
> (same dropdown pattern as embedding/reranker model selection), registered in the model catalog,
> driven by per-task prompts, with a dedicated isolated audit logger.
> Zero hardcoding. Swap the LLM at any time from the canvas — no code change, no redeployment.

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [Task Boundaries — What the Agent Does and Does Not Do](#2-task-boundaries)
3. [Files to Create](#3-files-to-create)
4. [Files to Modify](#4-files-to-modify)
5. [Model Catalog Registration](#5-model-catalog-registration)
6. [Per-Task Prompt Specifications](#6-per-task-prompt-specifications)
7. [Dedicated Audit Logger Specification](#7-dedicated-audit-logger-specification)
8. [Manifest & Canvas Wiring](#8-manifest--canvas-wiring)
9. [Configuration Fields](#9-configuration-fields)
10. [Implementation Sequence](#10-implementation-sequence)
11. [Enterprise Hardening — Known Gaps and Mitigations](#11-enterprise-hardening--known-gaps-and-mitigations)
12. [Autonomous Taxonomy Management](#12-autonomous-taxonomy-management)

---

## 1. Architecture Overview

```
Canvas UI (BlockInspector.jsx)
  "Agent Model" dropdown → GET /api/builder/models?role=chat
         │ user picks repo_id from active ONLINE_LLM catalog rows
         │ stored in design: blocks.agent_default.model_id = "century-agent"
         ▼
PUT /api/builder/platform/design → compiler_blocks.py → kb.project.yaml
  retrieval.agent_model: "century-agent"      ← stored in manifest
         │
         │ runtime: resolve_agent_llm_from_manifest(manifest)
         ▼
┌─────────────────────────────────────────────────────────────┐
│                    MODEL CATALOG (DB)                        │
│  repo_id: "century-agent"  (or any other ONLINE_LLM row)    │
│  model_class: ONLINE_LLM                                     │
│  base_url: https://dev-mlaa-g7-product.excelacom.in/         │
│  endpoint: centuryAgents/getLlmResponse/                     │
│  provider_tag: "century_http"    status: ACTIVE              │
└──────────────────────────┬──────────────────────────────────┘
                           │ get_catalog_row_by_repo_id()
                           ▼
┌──────────────────────────────────────────────────────────────┐
│         src/local_rag/providers/llm/century_http.py          │
│         CenturyHttpLLM  (implements LLMClient protocol)      │
│                                                              │
│  POST {base_url}{endpoint}                                   │
│  Body: {"user_query": "<prompt>"}                            │
│  — No streaming, no tool calls, no memory                    │
│  — Strict timeout, strict response parsing                   │
│  — Every call logged to century_agent.jsonl                  │
└───┬──────────────┬──────────────┬──────────────┬────────────┘
    │              │              │              │
    ▼              ▼              ▼              ▼
[INGEST]      [RETRIEVAL]   [RETRIEVAL]    [GENERATION]
Metadata      Intent        Query          Answer
Enrichment    Classifier    Decomposer     Synthesis
(per doc)     (pre-plan)    (multi-hop)    (post-retrieval)
```

**Core principle:** `CenturyHttpLLM` is a thin HTTP client. It has no state, no memory, no logic.
All task logic (what to ask, how to parse the answer) lives in the caller — one dedicated module per task.

**Model selection principle:** The backing LLM is chosen from the UI canvas the same way embedding
and reranker models are — a dropdown listing all active `ONLINE_LLM` catalog rows. The selection
is stored as `retrieval.agent_model` in `kb.project.yaml`. At runtime, the manifest value is resolved
to a catalog row. To swap from Lambda Labs to any other endpoint, register the new row in the catalog
and change the canvas selection — zero code change.

**Enterprise hardening principles (non-negotiable):**
- The catalog row (`CenturyHttpLLM`) is resolved **once per query** in `execute_retrieval_pipeline` and passed down. Never resolved twice.
- A **shared deadline** (`time.monotonic() + agent_query_budget_s`) is passed to both classifier and decomposer — the two serial LLM calls on the query path share a single time budget.
- `CatalogBoundLLM.complete()` uses `asyncio.run()` wrapping `complete_async()` — identical to `AnthropicLLM` and `OpenAICompatLLM` in this codebase. `generate_sync()` does not exist in `local_rag.llm`; `asyncio.run()` is the established sync pattern here.
- The audit logger strips URL query parameters before writing — guards against token-in-URL auth patterns used by AWS API Gateway / Azure APIM.
- The intent cache key includes a hash of `manifest.retrieval` — self-invalidating on any manifest change, correct across all manifest configs.

---

## 2. Task Boundaries

| Task | Caller Module | Input | Output | Does NOT do |
|---|---|---|---|---|
| **Intent Classification** | `src/local_rag/retrieval/intent_classifier.py` | Raw query string | `IntentResult` JSON | Retrieval, routing decisions, side effects |
| **Query Decomposition** | `src/local_rag/retrieval/intent_classifier.py` | Query + intent | `list[str]` subqueries | Retrieval, merging results |
| **Metadata Enrichment** | `src/local_rag/ingest/doc_enricher.py` (extended) | Filename + doc preview | `dict[str, str]` tags | Chunking, indexing, storage |
| **Answer Generation** | `src/local_rag/generation/pipeline.py` (existing) | Context + question | Answer string | Retrieval, citations, validation |

The agent **never**:
- Calls any tool or external API beyond the single endpoint
- Stores or reads persistent state
- Takes any action beyond producing its specified return value
- Runs autonomously or schedules follow-up tasks

### Why autonomous action is structurally impossible

`CenturyHttpLLM` is a synchronous POST → text response client. The model at the endpoint:
- Has no function-call or tool registry interface
- Has no network path back into your system
- Receives one string, returns one string

Whatever instructions the model was trained on, it cannot write to the vector store, read another document, or call another service. This is structural.

**The actual enforcement boundary is the response parser.** The model's text output is only meaningful if the parser acts on it. Each parser is a closed gate — it only passes values that already exist in a hardcoded allowlist. The model cannot inject new behavior by returning unexpected keys or values; they are silently dropped before any downstream code sees them.

### Response parser enforcement rules (non-negotiable)

These rules must be implemented in code — the prompt alone is not enforcement:

| Rule | Where enforced | Consequence of violation |
|---|---|---|
| `intent_type` must be in `retrieval.intent_types` from manifest (project-defined vocabulary, not hardcoded) | `_parse_intent_json()` | Logged as parse_failure + forced to `retrieval.fallback_intent` |
| `output_format` must be in `_VALID_FORMATS` frozenset | `_parse_intent_json()` | Default to `"paragraph"` |
| On classifier failure: return configured fallback `IntentResult` (`source="fallback"`, `confidence=0.0`) | `classify_query_intent()` | Fallback posture = `retrieval.fallback_intent` + no decomposition (confidence=0.0 gates that off automatically) |
| `content_category`: format/length only if no manifest allowlist; if `corpus.allowed_categories` set, must be in that closed set | `_parse_enrichment_json()` | Dropped if unsafe — code has no opinion on document taxonomy |
| `section_type`: same two-tier pattern | `_parse_enrichment_json()` | Dropped if unsafe |
| `entity_mentions` count: `corpus.agent.entity_max_count` (default 10, not 5) | `_parse_enrichment_json()` | Excess items dropped — operator sets the ceiling |
| `entity_mentions` per-item length: `corpus.agent.entity_max_chars` (default 150) | `_parse_enrichment_json()` | Items exceeding limit are truncated before storage |
| `entity_N` stored as individual fields (not comma-joined blob) | `_parse_enrichment_json()` | Each entity is independently filterable via the active vector backend's metadata filter |
| Only keys in `ALLOWED_CORPUS_TAG_KEYS` are read from LLM output | `_parse_enrichment_json()` — **iterates YOUR allowlist, not the LLM's keys** | Unknown keys are never visited, go nowhere |
| Subquery count: `retrieval.max_subqueries` from manifest (default 6) | `_parse_decompose_json()` | Excess subqueries dropped — budget is a project decision |
| On decomposer failure: `[]` subqueries → single-query baseline (no regex substitute) | `build_retrieval_plan()` | Regex decomposer removed — it silently misdecomposed non-RFP queries |
| `confidence` clamped to [0.0, 1.0] | `_parse_intent_json()` | No out-of-range float can affect thresholds |

**The critical parser pattern** — iterate your allowlist, not the LLM's keys:
```python
# CORRECT — LLM cannot inject keys
for key in ALLOWED_CORPUS_TAG_KEYS:
    value = parsed.get(key)

# WRONG — LLM controls what gets processed
for key, value in parsed.items():
    if key in ALLOWED_CORPUS_TAG_KEYS:
        ...
```
Both patterns produce the same output for compliant responses. The first pattern is safe against malformed or adversarial responses because the LLM cannot cause a key to be iterated that isn't in your set.

---

## 3. Files to Create

### 3A. `src/local_rag/providers/llm/century_http.py`
**Purpose:** Two things in one file:
1. `CenturyHttpLLM` — HTTP client for the `{"user_query": ""}` endpoint format
2. `resolve_agent_llm_from_manifest()` — single entry point that routes any catalog row to the right client

```python
"""
Century Agent LLM provider and manifest-based agent LLM resolver.

CenturyHttpLLM:
  Sends every request as POST {base_url}{endpoint} with body {"user_query": "<prompt>"}.
  Used when the catalog row has provider_tag="century_http".
  Does nothing else.

resolve_agent_llm_from_manifest(manifest):
  Reads retrieval.agent_model from the manifest (set by the canvas dropdown),
  resolves the catalog row, and routes to the right LLMClient:
    "century_http"  → CenturyHttpLLM
    anything else   → CatalogBoundLLM (wraps existing llm_generation_context)

  This means any ONLINE_LLM catalog row — OpenAI, Anthropic, Ollama, custom — works
  as an agent model. Switch from the canvas; no code change required.
"""
from __future__ import annotations

import time
import httpx

from local_rag.agent.logger import log_agent_request, log_agent_response, log_agent_error


# ---------------------------------------------------------------------------
# CenturyHttpLLM — {"user_query": ""} endpoint format
# ---------------------------------------------------------------------------

class CenturyHttpLLM:
    """HTTP LLM client for the Century Agent endpoint. Strictly bounded — posts and returns, nothing more."""

    PROVIDER_TAG = "century_http"

    def __init__(self, *, base_url: str, endpoint: str, api_key: str = "", timeout_s: float = 8.0) -> None:
        self._url = f"{base_url.rstrip('/')}/{endpoint.lstrip('/')}"
        self._api_key = api_key
        self._timeout_s = timeout_s

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self._api_key:
            h["Authorization"] = f"Bearer {self._api_key}"
        return h

    @staticmethod
    def _sanitize_url_for_log(url: str) -> str:
        # Strip query params that may contain token-in-URL auth (AWS API GW, Azure APIM, etc.)
        from urllib.parse import urlparse, urlunparse
        p = urlparse(url)
        return urlunparse((p.scheme, p.netloc, p.path, p.params, "", ""))

    def _post(self, prompt: str, *, task_type: str, request_id: str, deadline: float | None = None) -> str:
        log_agent_request(task_type=task_type, request_id=request_id, url=self._sanitize_url_for_log(self._url))
        if deadline is not None:
            import time as _time
            remaining = deadline - _time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"Agent deadline exceeded before {task_type} call")
            effective_timeout = min(self._timeout_s, remaining)
        else:
            effective_timeout = self._timeout_s
        t0 = time.perf_counter()
        last_exc: Exception | None = None
        for attempt in range(2):  # 1 immediate retry on 5xx/connection error; honor Retry-After on 429
            try:
                with httpx.Client(timeout=effective_timeout) as client:
                    resp = client.post(self._url, json={"user_query": prompt}, headers=self._headers())
                    if resp.status_code == 429:
                        # Rate-limited — do not retry blindly; surface to caller with context
                        raise httpx.HTTPStatusError(
                            f"Rate limited (429) by agent endpoint after {attempt + 1} attempt(s). "
                            f"Retry-After: {resp.headers.get('Retry-After', 'not specified')}",
                            request=resp.request, response=resp,
                        )
                    resp.raise_for_status()
                raw = resp.text
                log_agent_response(task_type=task_type, request_id=request_id,
                                   raw=raw, latency_ms=(time.perf_counter() - t0) * 1000)
                return raw
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code < 500:
                    raise  # 4xx (except 429 above) — client error, do not retry
                last_exc = exc
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                last_exc = exc
            except Exception as exc:
                log_agent_error(task_type=task_type, request_id=request_id,
                                error=exc, latency_ms=(time.perf_counter() - t0) * 1000)
                raise
            # Only reaches here on retryable error (5xx, timeout, connection)
            if attempt == 0:
                import time as _t
                _t.sleep(0.5)  # brief fixed backoff before single retry
        # Both attempts failed
        log_agent_error(task_type=task_type, request_id=request_id,
                        error=last_exc, latency_ms=(time.perf_counter() - t0) * 1000)
        raise last_exc

    def complete(self, *, system: str, user: str, max_tokens: int, deadline: float | None = None) -> str:
        import uuid
        prompt = f"{system}\n\n{user}" if system.strip() else user
        return self._post(prompt, task_type="complete", request_id=str(uuid.uuid4()), deadline=deadline)

    async def complete_async(self, *, system: str, user: str, max_tokens: int, deadline: float | None = None) -> str:
        import asyncio
        return await asyncio.get_running_loop().run_in_executor(
            None, lambda: self.complete(system=system, user=user, max_tokens=max_tokens, deadline=deadline)
        )

    def provider_name(self) -> str:
        return self.PROVIDER_TAG


# ---------------------------------------------------------------------------
# CatalogBoundLLM — wraps any standard provider via llm_generation_context
# ---------------------------------------------------------------------------

class CatalogBoundLLM:
    """
    LLMClient that uses llm_generation_context to inject a specific catalog row's
    credentials (provider, api_key, model, base_url) per-call.

    This is how we make OpenAI, Anthropic, Ollama, etc. work with a specific
    catalog row without touching global config.
    llm_generation_context is already used by AnthropicLLM for the same purpose.

    complete() mirrors the pattern used by AnthropicLLM and OpenAICompatLLM in this codebase:
    asyncio.run() wrapping generate_async(). There is no generate_sync() in local_rag.llm —
    the sync path is always asyncio.run() in this codebase.
    """

    def __init__(self, *, provider: str, api_key: str, model: str, base_url: str) -> None:
        self._provider = provider
        self._api_key = api_key
        self._model = model
        self._base_url = base_url

    async def complete_async(self, *, system: str, user: str, max_tokens: int) -> str:
        from local_rag import llm as llm_mod
        from local_rag.llm import llm_generation_context
        with llm_generation_context(
            provider=self._provider,
            api_key=self._api_key,
            model=self._model,
            base_url=self._base_url,
        ):
            return await llm_mod.generate_async(
                user, "",
                system=system,
                user_message=user,
                max_tokens=max_tokens,
            )

    def complete(self, *, system: str, user: str, max_tokens: int) -> str:
        import asyncio
        return asyncio.run(self.complete_async(system=system, user=user, max_tokens=max_tokens))

    def provider_name(self) -> str:
        return self._provider


# ---------------------------------------------------------------------------
# resolve_agent_llm_from_manifest — single entry point for all callers
# ---------------------------------------------------------------------------

def resolve_agent_llm_from_manifest(manifest: dict):
    """
    Read retrieval.agent_model from the project manifest (set by the canvas UI),
    resolve the catalog row, and return the right LLMClient.

    Routing:
      provider_tag == "century_http"  → CenturyHttpLLM ({"user_query": ""} format)
      anything else                   → CatalogBoundLLM (standard provider via llm_generation_context)
    """
    from local_rag.db.model_catalog_types import ModelClass
    from local_rag.db.model_catalog_store import get_catalog_row_by_repo_id, decrypt_catalog_api_key

    agent_model = (manifest or {}).get("retrieval", {}).get("agent_model", "").strip()
    if not agent_model:
        raise RuntimeError(
            "No agent model configured. "
            "Select an agent model in the canvas pipeline settings."
        )
    row = get_catalog_row_by_repo_id(agent_model, model_class=ModelClass.ONLINE_LLM, active_only=True)
    if row is None:
        raise RuntimeError(
            f"Agent model {agent_model!r} not found as an active ONLINE_LLM in the catalog."
        )

    api_key = ""
    if row.api_key_enc:
        api_key = decrypt_catalog_api_key(row)

    tag = (row.provider_tag or "openai_compat").strip().lower()

    if tag == "century_http":
        base_url = (row.base_url or "").strip()
        endpoint = (row.endpoint or "").strip()
        if not base_url or not endpoint:
            raise RuntimeError(
                f"Catalog row {agent_model!r} has provider_tag='century_http' "
                f"but is missing base_url or endpoint."
            )
        return CenturyHttpLLM(base_url=base_url, endpoint=endpoint, api_key=api_key)

    # Standard provider (openai_compat, openai, ollama, groq, anthropic, etc.)
    base_url = (row.base_url or "").strip()
    return CatalogBoundLLM(
        provider=tag,
        api_key=api_key,
        model=row.repo_id,
        base_url=base_url,
    )
```

---

### 3B. `src/local_rag/agent/__init__.py`
Empty init — marks as package.

---

### 3C. `src/local_rag/agent/logger.py`
**Purpose:** Dedicated, isolated, structured JSON audit logger for every Century Agent call.

```python
"""
Century Agent audit logger.

Writes structured JSON lines to {LOG_DIR}/agent/century_agent.jsonl.
Completely isolated from the main application logger (propagate=False).
Logs every request, response, and error. Never logs PII or API keys.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

_AGENT_LOGGER_NAME = "century-agent"
_MAX_BYTES = 10 * 1024 * 1024   # 10 MB per file
_BACKUP_COUNT = 5
_PROMPT_MAX_CHARS = 500          # Truncate long prompts in logs (not PII, just length control)
_RESPONSE_MAX_CHARS = 1000

_agent_log: logging.Logger | None = None
_agent_handler: RotatingFileHandler | None = None


def _get_log_dir() -> Path:
    try:
        from local_rag.runtime_config.paths import active_log_dir
        return active_log_dir() / "agent"
    except Exception:
        return Path("logs") / "agent"


def _build_agent_logger() -> logging.Logger:
    global _agent_handler
    logger = logging.getLogger(_AGENT_LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False   # CRITICAL: never bleed into main app logger

    log_dir = _get_log_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "century_agent.jsonl"

    _agent_handler = RotatingFileHandler(
        str(log_path),
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    _agent_handler.setLevel(logging.DEBUG)
    _agent_handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_agent_handler)
    return logger


def _logger() -> logging.Logger:
    global _agent_log
    if _agent_log is None:
        _agent_log = _build_agent_logger()
    return _agent_log


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _safe_truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"...[truncated {len(text) - max_chars} chars]"


def _write(entry: dict[str, Any]) -> None:
    try:
        _logger().info(json.dumps(entry, ensure_ascii=False))
    except Exception:
        pass  # Logger must never raise


def log_agent_request(*, task_type: str, request_id: str, url: str) -> None:
    """Log an outbound request BEFORE the HTTP call. No prompt logged here (logged with response)."""
    _write({
        "ts": _now_iso(),
        "event": "request",
        "task_type": task_type,
        "request_id": request_id,
        "url": url,
    })


def log_agent_response(
    *,
    task_type: str,
    request_id: str,
    raw: str,
    latency_ms: float,
    parsed: Any = None,
) -> None:
    """Log a successful response after parsing."""
    _write({
        "ts": _now_iso(),
        "event": "response",
        "task_type": task_type,
        "request_id": request_id,
        "latency_ms": round(latency_ms, 2),
        "success": True,
        "raw_chars": len(raw),
        "raw_preview": _safe_truncate(raw, _RESPONSE_MAX_CHARS),
        "parsed": parsed,
    })


def log_agent_error(
    *,
    task_type: str,
    request_id: str,
    error: Exception,
    latency_ms: float,
    context: dict[str, Any] | None = None,
) -> None:
    """Log a failure with full error context."""
    _write({
        "ts": _now_iso(),
        "event": "error",
        "task_type": task_type,
        "request_id": request_id,
        "latency_ms": round(latency_ms, 2),
        "success": False,
        "error_type": type(error).__name__,
        "error_message": str(error),
        "context": context or {},
    })


def log_agent_parse_failure(
    *,
    task_type: str,
    request_id: str,
    raw: str,
    reason: str,
) -> None:
    """Log when the response cannot be parsed into the expected structure."""
    _write({
        "ts": _now_iso(),
        "event": "parse_failure",
        "task_type": task_type,
        "request_id": request_id,
        "reason": reason,
        "raw_preview": _safe_truncate(raw, _RESPONSE_MAX_CHARS),
    })


def rotate_agent_log() -> None:
    """Force rotation of the agent log file (for admin use)."""
    if _agent_handler is not None:
        _agent_handler.doRollover()
```

---

### 3D. `src/local_rag/retrieval/intent_classifier.py`
**Purpose:** Intent classification and query decomposition. Classifier always runs — fail-operational with configured fallback posture and intent cache.

```python
"""
Intent classifier and query decomposer.

Design: fail-operational, not fail-silent.

classify_query_intent() ALWAYS returns an IntentResult. Never returns None.
On LLM failure or timeout:
  → returns a configured fallback IntentResult (intent_type=fallback_intent, confidence=0.0,
    source="fallback") — a pre-agreed safe posture, not a random default.
  → the confidence=0.0 on the fallback automatically gates off decomposition
    (threshold is 0.6), so degraded mode = correct intent for routing + no decomposition.
  → every fallback is logged with reason for ops visibility.

Intent cache (in-process, per-worker):
  → keyed on SHA256(query + project_id + sorted(intent_types))
  → TTL configurable via manifest retrieval.intent_cache_ttl_s (default 300s)
  → eliminates LLM cost and latency for repeated queries (dominant pattern in enterprise RAG)
  → cache miss always calls LLM fresh

Intent vocabulary:
  → read from manifest retrieval.intent_types — project's domain terms
  → code ships domain-neutral defaults; projects define their own vocabulary
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Literal

from local_rag.agent.logger import log_agent_response, log_agent_parse_failure
from local_rag.logger import log

# ---------------------------------------------------------------------------
# Per-task prompts — defaults; overridable via manifest
# ---------------------------------------------------------------------------

INTENT_CLASSIFY_PROMPT = """\
You are an intent classifier for a document retrieval system. Analyse the query \
and return ONLY a JSON object with these exact keys:

{{
  "intent_type": one of {intent_types},
  "entities": [list of named entities explicitly mentioned in the query],
  "requires_parallel_collections": true or false,
  "output_format": one of ["paragraph", "list", "table", "structured_document"],
  "confidence": float between 0.0 and 1.0
}}

Rules:
- Return JSON only. No explanation, no markdown, no commentary.
- If unsure about intent_type, use "{fallback_intent}".
- entities must be actual named things in the query, not generic words.
- requires_parallel_collections is true only when the query explicitly references \
  two distinct document sets that must be compared.
- confidence reflects certainty in the intent_type classification only.

Query: {{query}}"""

DECOMPOSE_PROMPT = """\
You are a query decomposer for a document retrieval system. \
The query has been classified as intent_type "{intent_type}". \
Break it into focused, self-contained sub-questions that together cover \
everything needed to answer the original query.

Rules:
- Return ONLY a JSON array of strings. No explanation, no markdown.
- Each sub-question must be fully self-contained — no pronouns referencing other sub-questions.
- If the query is already simple and focused, return a JSON array with just the original query.
- Minimum: 1. Maximum: {max_subqueries}.
- Do not add sub-questions beyond what the query actually requires.

Query: {{query}}"""

# ---------------------------------------------------------------------------
# Domain-neutral defaults — projects override via manifest retrieval.intent_types
# ---------------------------------------------------------------------------
_DEFAULT_INTENT_TYPES = [
    "lookup",       # single-fact or definition retrieval
    "extraction",   # pull specific values/fields from documents
    "synthesis",    # summarise or combine across multiple sources
    "comparison",   # compare two or more things explicitly
    "analysis",     # deeper reasoning over retrieved content
]
_DEFAULT_FALLBACK_INTENT = "lookup"
_DEFAULT_MAX_SUBQUERIES = 6
_DEFAULT_CACHE_TTL_S = 300.0   # 5 minutes — matches LLM prompt cache TTL


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

@dataclass
class IntentResult:
    intent_type: str = "lookup"
    entities: list[str] = field(default_factory=list)
    requires_parallel_collections: bool = False
    output_format: str = "paragraph"
    confidence: float = 0.0
    source: Literal["llm", "cache", "fallback"] = "llm"
    raw_response: str = ""


# ---------------------------------------------------------------------------
# Intent cache — in-process, per-worker, TTL-based
# ---------------------------------------------------------------------------

@dataclass
class _CacheEntry:
    result: IntentResult
    expires_at: float


_intent_cache: dict[str, _CacheEntry] = {}


def _manifest_retrieval_hash(manifest: dict | None) -> str:
    # Include the full retrieval section in the key so any manifest change
    # (intent_types, fallback_intent, thresholds) automatically invalidates stale cache entries.
    # Multi-worker deployments: each worker has its own in-process cache (by design);
    # they will all miss on the first query after a manifest change and re-fill independently.
    try:
        section = json.dumps((manifest or {}).get("retrieval", {}), sort_keys=True)
    except Exception:
        section = ""
    return hashlib.sha256(section.encode()).hexdigest()[:16]


def _cache_key(query: str, project_id: str, intent_types: frozenset[str], manifest: dict | None = None) -> str:
    manifest_sig = _manifest_retrieval_hash(manifest)
    payload = f"{project_id}:{manifest_sig}:{sorted(intent_types)}:{query.strip().lower()}"
    return hashlib.sha256(payload.encode()).hexdigest()


def _cache_get(key: str) -> IntentResult | None:
    entry = _intent_cache.get(key)
    if entry is None:
        return None
    if time.monotonic() > entry.expires_at:
        del _intent_cache[key]
        return None
    return entry.result


def _cache_put(key: str, result: IntentResult, ttl_s: float) -> None:
    if ttl_s <= 0:
        return
    _intent_cache[key] = _CacheEntry(
        result=result,
        expires_at=time.monotonic() + ttl_s,
    )


# ---------------------------------------------------------------------------
# Manifest config resolvers
# ---------------------------------------------------------------------------

def _resolve_intent_types(manifest: dict | None) -> frozenset[str]:
    try:
        raw = (manifest or {}).get("retrieval", {}).get("intent_types")
        if isinstance(raw, list) and raw:
            return frozenset(str(v).strip().lower() for v in raw if str(v).strip())
    except Exception:
        pass
    return frozenset(_DEFAULT_INTENT_TYPES)


def _resolve_fallback_intent(manifest: dict | None) -> str:
    try:
        v = (manifest or {}).get("retrieval", {}).get("fallback_intent", "").strip().lower()
        if v:
            return v
    except Exception:
        pass
    return _DEFAULT_FALLBACK_INTENT


def _resolve_max_subqueries(manifest: dict | None) -> int:
    try:
        v = (manifest or {}).get("retrieval", {}).get("max_subqueries")
        if v is not None:
            return max(1, int(v))
    except Exception:
        pass
    return _DEFAULT_MAX_SUBQUERIES


def _resolve_cache_ttl(manifest: dict | None) -> float:
    try:
        v = (manifest or {}).get("retrieval", {}).get("intent_cache_ttl_s")
        if v is not None:
            return max(0.0, float(v))
    except Exception:
        pass
    return _DEFAULT_CACHE_TTL_S


def _resolve_project_id(manifest: dict | None) -> str:
    try:
        return str((manifest or {}).get("project", {}).get("id", "default"))
    except Exception:
        return "default"


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------

_VALID_FORMATS = frozenset({"paragraph", "list", "table", "structured_document"})


def _parse_intent_json(
    raw: str,
    request_id: str,
    *,
    valid_intents: frozenset[str],
    fallback_intent: str,
) -> IntentResult:
    text = raw.strip()
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        text = text[start:end + 1]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        log_agent_parse_failure(task_type="intent_classify", request_id=request_id,
                                raw=raw, reason=f"JSON decode error: {exc}")
        return IntentResult(intent_type=fallback_intent, confidence=0.0,
                            source="fallback", raw_response=raw)
    if not isinstance(data, dict):
        log_agent_parse_failure(task_type="intent_classify", request_id=request_id,
                                raw=raw, reason="Response is not a JSON object")
        return IntentResult(intent_type=fallback_intent, confidence=0.0,
                            source="fallback", raw_response=raw)
    intent = str(data.get("intent_type", fallback_intent)).strip().lower()
    if intent not in valid_intents:
        log_agent_parse_failure(
            task_type="intent_classify", request_id=request_id, raw=raw,
            reason=f"intent_type {intent!r} not in configured vocabulary {sorted(valid_intents)} "
                   f"— forced to fallback. Add {intent!r} to manifest retrieval.intent_types if valid.",
        )
        intent = fallback_intent
    fmt = str(data.get("output_format", "paragraph")).strip().lower()
    if fmt not in _VALID_FORMATS:
        fmt = "paragraph"
    entities = data.get("entities", [])
    if not isinstance(entities, list):
        entities = []
    entities = [str(e).strip() for e in entities if str(e).strip()]
    confidence = min(1.0, max(0.0, float(data.get("confidence", 0.0))))
    return IntentResult(
        intent_type=intent,
        entities=entities,
        requires_parallel_collections=bool(data.get("requires_parallel_collections", False)),
        output_format=fmt,
        confidence=confidence,
        source="llm",
        raw_response=raw,
    )


def _parse_decompose_json(
    raw: str, query: str, request_id: str, *, max_subqueries: int
) -> list[str]:
    text = raw.strip()
    start, end = text.find("["), text.rfind("]")
    if start >= 0 and end > start:
        text = text[start:end + 1]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        log_agent_parse_failure(task_type="decompose", request_id=request_id,
                                raw=raw, reason=f"JSON decode error: {exc}")
        return [query]
    if not isinstance(data, list):
        return [query]
    parts = [str(s).strip() for s in data if str(s).strip()]
    return parts[:max_subqueries] if parts else [query]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def classify_query_intent(
    query: str,
    *,
    llm_client,
    manifest: dict | None = None,
    prompt_override: str | None = None,
    deadline: float | None = None,
) -> IntentResult:
    """
    Classify the intent of a query. ALWAYS returns an IntentResult — never raises, never returns None.

    Execution order:
      1. Cache hit  → return cached result immediately (source="cache")
      2. LLM call   → parse response, cache on success (source="llm")
      3. Any failure → return configured fallback posture (source="fallback"):
                       intent_type=fallback_intent, confidence=0.0
                       confidence=0.0 automatically gates off decomposition
                       every fallback is logged with the failure reason for ops visibility

    The fallback posture is not a neutral no-op — it is a pre-agreed safe retrieval
    posture that the project admin configured in manifest retrieval.fallback_intent.
    "lookup" (the default) means: retrieve broadly, return as-is, no decomposition.
    Projects can set a domain-appropriate fallback — e.g. "synthesis" for analytical corpora.
    """
    valid_intents = _resolve_intent_types(manifest)
    fallback_intent = _resolve_fallback_intent(manifest)
    cache_ttl = _resolve_cache_ttl(manifest)
    project_id = _resolve_project_id(manifest)

    cache_key = _cache_key(query, project_id, valid_intents, manifest)
    cached = _cache_get(cache_key)
    if cached is not None:
        log.debug("[intent_classifier] cache hit for query (project=%s)", project_id)
        return cached

    request_id = str(uuid.uuid4())
    intent_types_str = json.dumps(sorted(valid_intents))
    if prompt_override:
        prompt = prompt_override.replace("{query}", query.strip())
    else:
        prompt = (
            INTENT_CLASSIFY_PROMPT
            .replace("{intent_types}", intent_types_str)
            .replace("{fallback_intent}", fallback_intent)
            .replace("{query}", query.strip())
        )

    try:
        raw = llm_client.complete(system="", user=prompt, max_tokens=256, deadline=deadline)
        result = _parse_intent_json(raw, request_id,
                                    valid_intents=valid_intents,
                                    fallback_intent=fallback_intent)
        log_agent_response(
            task_type="intent_classify", request_id=request_id, raw=raw, latency_ms=0,
            parsed={"intent_type": result.intent_type, "confidence": result.confidence,
                    "source": result.source},
        )
        # Cache the result regardless of whether it was an LLM or parse-level fallback.
        # Parse-level fallbacks (model returned wrong intent) are still cacheable —
        # the model will likely return the same wrong answer for the same query.
        _cache_put(cache_key, result, cache_ttl)
        return result

    except Exception as exc:
        # LLM call itself failed (timeout, network, HTTP error).
        # Return the configured fallback posture. Never raise to caller.
        log.warning(
            "[intent_classifier] LLM call failed (project=%s, error=%s) — "
            "returning fallback posture (intent=%s, confidence=0.0). "
            "This will suppress decomposition for this query.",
            project_id, exc, fallback_intent,
        )
        fallback_result = IntentResult(
            intent_type=fallback_intent,
            confidence=0.0,
            source="fallback",
        )
        # Do NOT cache fallback — next request should retry the LLM.
        return fallback_result


def decompose_query(
    query: str,
    *,
    intent_type: str,
    llm_client,
    manifest: dict | None = None,
    prompt_override: str | None = None,
    deadline: float | None = None,
) -> list[str]:
    """
    Decompose a query into self-contained subqueries.
    Returns list[str]. On any failure, returns [query] — single query, no decomposition.
    max_subqueries and other budget decisions are read from manifest.
    """
    max_subqueries = _resolve_max_subqueries(manifest)
    request_id = str(uuid.uuid4())
    if prompt_override:
        prompt = prompt_override.replace("{query}", query.strip()).replace("{intent_type}", intent_type)
    else:
        prompt = (
            DECOMPOSE_PROMPT
            .replace("{intent_type}", intent_type)
            .replace("{max_subqueries}", str(max_subqueries))
            .replace("{query}", query.strip())
        )
    try:
        raw = llm_client.complete(system="", user=prompt, max_tokens=512, deadline=deadline)
        subqueries = _parse_decompose_json(raw, query, request_id, max_subqueries=max_subqueries)
        log_agent_response(task_type="decompose", request_id=request_id, raw=raw, latency_ms=0,
                           parsed={"subquery_count": len(subqueries)})
        return subqueries
    except Exception as exc:
        log.warning("[intent_classifier] decompose failed: %s — single query retrieval", exc)
        return [query]
```

---

## 4. Files to Modify

### 4A. `src/local_rag/providers/llm/factory.py`
**Change:** None required.

`CenturyHttpLLM` and `CatalogBoundLLM` are never instantiated through `build_llm_provider()`.
All agent LLM instantiation goes through `resolve_agent_llm_from_manifest(manifest)` in `century_http.py`.
No factory registration needed.

The factory's `build_llm_provider()` is still used for answer generation (existing path) — that is unchanged.

---

### 4B. `src/local_rag/retrieval/retrieval_execute_phases.py`
**Change:** Insert intent classification between KB preflight (line 396) and `build_retrieval_plan` (line 397).

```python
# Add at top of file:
from local_rag.retrieval.intent_classifier import classify_query_intent, decompose_query, IntentResult

# In execute_retrieval_pipeline(), after line 396 (preflight_kb call):
# `manifest` is already in scope at this point (passed into execute_retrieval_pipeline)

# --- INTENT CLASSIFICATION (new block) ---
# ENTERPRISE RULE: resolve the agent LLM client once here and pass it down to both
# classify_query_intent and decompose_query (called later inside build_retrieval_plan).
# Never call resolve_agent_llm_from_manifest() twice per query — it does a DB catalog
# lookup and key decrypt on every call.
#
# ENTERPRISE RULE: compute a shared deadline for the entire agent budget on the query path.
# Both classifier and decomposer run serially — they share one time budget, not two independent
# timeouts. If classification takes 7.8s of an 8s budget, decomposition gets 0.2s, not another 8s.
import time as _agent_time
_agent_deadline = _agent_time.monotonic() + float(getattr(retrieval_cfg, "intent_timeout_s", 8.0))

intent_result: IntentResult = IntentResult()   # zero-confidence fallback as default
_agent_llm_client = None
if _intent_classification_enabled(retrieval_cfg):
    try:
        from local_rag.providers.llm.century_http import resolve_agent_llm_from_manifest
        _agent_llm_client = resolve_agent_llm_from_manifest(manifest)
        intent_result = classify_query_intent(
            query,
            llm_client=_agent_llm_client,
            manifest=manifest,
            prompt_override=retrieval_cfg.intent_classify_prompt or None,
            deadline=_agent_deadline,
        )
        # classify_query_intent never raises — it already handled the LLM failure internally
        # and returned a fallback IntentResult. This except only fires for resolve_agent_llm_from_manifest
        # failures (misconfigured catalog, no agent_model in manifest, etc.).
    except Exception as exc:
        log.warning(
            "[retrieval] Agent LLM not available — intent classification using fallback posture: %s",
            exc,
        )
        # intent_result stays as the zero-confidence fallback IntentResult defined above.
        # No decomposition will run (confidence=0.0 < threshold). Routing uses fallback intent type.
# --- END INTENT CLASSIFICATION ---

# Pass the already-resolved client and shared deadline into build_retrieval_plan so decomposition
# reuses the same client instance and respects the remaining query-path budget.
plan = build_retrieval_plan(
    query, retrieval_cfg, intent_result=intent_result,
    agent_llm_client=_agent_llm_client, agent_deadline=_agent_deadline,
)
```

Add helper — renamed from `_should_classify_intent` (semantics changed: no longer "should we try the LLM call", now simply "is classification mode enabled"):
```python
def _intent_classification_enabled(retrieval_cfg) -> bool:
    from local_rag.retrieval.adaptive_policy import resolve_mode
    return resolve_mode(retrieval_cfg.intent_classification_mode) != "off"
```

---

### 4C. `src/local_rag/retrieval/retrieval_execute_phases.py` — `RetrievalPlan` and `build_retrieval_plan`

**Change:** Extend `RetrievalPlan` with `intent_type` field and update `build_retrieval_plan`
to accept and use `IntentResult` for query decomposition.

```python
# RetrievalPlan (line 17-22): add two fields with defaults
@dataclass
class RetrievalPlan:
    query_route: str
    rrf_dense_weight: float | None
    rrf_sparse_weight: float | None
    subqueries: list[str]
    intent_type: str = "lookup"         # NEW
    intent_confidence: float = 0.0      # NEW

# build_retrieval_plan() signature (line 62): add intent_result, agent_llm_client, agent_deadline params
# agent_llm_client: already-resolved LLMClient from execute_retrieval_pipeline — do NOT call
#   resolve_agent_llm_from_manifest() again here. That is a DB catalog lookup + key decrypt per call.
# agent_deadline: shared monotonic deadline for both classifier and decomposer on the query path.
def build_retrieval_plan(
    query: str,
    retrieval_cfg: RetrievalConfig,
    *,
    intent_result: IntentResult | None = None,
    agent_llm_client=None,
    agent_deadline: float | None = None,
) -> RetrievalPlan:
    ...
    # Decomposition strategy — confidence GATES decomposition, not classification:
    # intent_result is None → caller did not run classifier at all; baseline single-query retrieval
    # intent_result.confidence < threshold → classifier ran (live or fallback); single-query baseline
    #   (this is correct: fallback posture has confidence=0.0, so it never triggers decomposition)
    # intent_result.confidence >= threshold → classifier ran with high confidence; LLM decomposition
    #
    # Confidence gates decomposition only. intent_type is used for routing regardless of confidence.
    subqueries: list[str] = []
    if resolve_mode(retrieval_cfg.multi_hop_mode) != "off":
        decompose_threshold = float(getattr(retrieval_cfg, "intent_decompose_threshold", 0.6))
        if intent_result is not None and intent_result.confidence >= decompose_threshold:
            try:
                # Use the already-resolved client — never call resolve_agent_llm_from_manifest here.
                if agent_llm_client is None:
                    from local_rag.providers.llm.century_http import resolve_agent_llm_from_manifest
                    agent_llm_client = resolve_agent_llm_from_manifest(manifest)
                subqueries = decompose_query(
                    query,
                    intent_type=intent_result.intent_type,
                    llm_client=agent_llm_client,
                    manifest=manifest,
                    prompt_override=retrieval_cfg.decompose_prompt or None,
                    deadline=agent_deadline,
                )
            except Exception:
                subqueries = []   # decomposer failed → single-query, not regex substitute
        # If intent_result is None or confidence < threshold: subqueries stays []
        # Caller treats [] as "run original query once" — single-query baseline, no decomposition.
        # This includes the fallback posture (source="fallback", confidence=0.0) — correct behaviour.

    return RetrievalPlan(
        query_route=query_route,
        rrf_dense_weight=rrf_dense_weight,
        rrf_sparse_weight=rrf_sparse_weight,
        subqueries=subqueries,
        intent_type=intent_result.intent_type if intent_result else "lookup",
        intent_confidence=intent_result.confidence if intent_result else 0.0,
    )
```

---

### 4D. `src/local_rag/retrieval/__init__.py` — `RetrievalMetadata`
**Change:** Add `intent_type` and `intent_confidence` fields with safe defaults.

```python
# In RetrievalMetadata dataclass, after line 43 (no_match_forensics_mode):
intent_type: str = "lookup"
intent_confidence: float = 0.0
intent_classification_mode: str = "auto"
```

**Change:** In `finalize_retrieval_outcome` (retrieval_execute_phases.py line 337), pass new fields:
```python
metadata = RetrievalMetadata(
    ...existing fields...,
    intent_type=plan.intent_type,
    intent_confidence=plan.intent_confidence,
    intent_classification_mode=retrieval_cfg.intent_classification_mode,
)
```

---

### 4E. `src/local_rag/core/rag_config.py`
**Change:** Add five new fields to `RetrievalConfig`.

```python
# After line 30 (query_routing_mode):
intent_classification_mode: str = "auto"    # auto|on|off
intent_classify_prompt: str = ""            # empty = use built-in default
decompose_prompt: str = ""                  # empty = use built-in default
intent_decompose_threshold: float = 0.6     # confidence below this → no decomposition
intent_timeout_s: float = 8.0              # tight: on critical query path
```

---

### 4F. `src/local_rag/design/pipeline_topology.py`
**Change:** Register `intent_classifier` as an optional pipeline block.

```python
# In OPTIONAL_PIPELINE_BLOCKS frozenset (line 13-14):
OPTIONAL_PIPELINE_BLOCKS: frozenset[str] = frozenset({
    "enrich",
    "semantic_chunk",
    "multi_hop",
    "s3_connector",
    "query_router",
    "elastic_sparse",
    "intent_classifier",   # NEW
})
```

---

### 4G. `src/local_rag/design/pipeline_compile.py`
**Change:** Add `intent_classifier` block activation in `_apply_optional_block_activation`.

```python
# After the query_router block (lines 82-87), add:
if "intent_classifier" in active:
    retrieve = dict(effective.get("retrieve") or {})
    mode = str(retrieve.get("intent_classification_mode", "auto")).strip().lower()
    if mode == "off":
        retrieve["intent_classification_mode"] = "on"
    effective["retrieve"] = retrieve
```

---

### 4H. `src/local_rag/project/loader_retrieval_env.py`
**Change:** Map manifest field to environment variable.

```python
# In _ADAPTIVE_FIELD_MAP (or equivalent mapping list), add:
("intent_classification", "INTENT_CLASSIFICATION_MODE"),
```

---

### 4I. `src/local_rag/ingest/doc_enricher.py`
**Change:** Add `century-agent` path that calls `CenturyHttpLLM` with a dedicated enrichment prompt.

```python
# Add new constant — dedicated enrichment prompt (separate from classify/decompose prompts)
_CENTURY_ENRICH_PROMPT_TEMPLATE = """\
You extract metadata tags for a document search index.
Return ONLY a JSON object with these exact keys:

{{
  "content_category": {cat_instruction},
  "section_type": {sec_instruction},
  "entity_mentions": [list of named entities explicitly present in the excerpt: \
standards, regulations, products, organizations, proper nouns]
}}

Rules:
- Return JSON only. No explanation, no markdown, no commentary.
- entity_mentions must be things explicitly named in the text, not inferred or general.
- If a field is genuinely uncertain, use an empty string — do not guess.

Filename: {{filename}}

Document excerpt:
---
{{preview}}
---"""

def _build_enrich_prompt(filename: str, preview: str, *, manifest: dict | None) -> str:
    """
    Build the enrichment prompt with project-specific category and section type lists injected.

    If manifest defines corpus.allowed_categories and corpus.allowed_section_types, those
    are injected into the prompt and the parser enforces them as a closed enum.

    If not configured, the prompt instructs the model to use its own judgment to describe
    the document type in a short, lowercase phrase (1-3 words). The parser then enforces
    only format/length safety — no semantic closed set. This is correct: the code has no
    opinion on what enterprise document types exist. The project admin defines that.
    """
    cats = _resolve_allowed_values(manifest, "categories")
    sections = _resolve_allowed_values(manifest, "section_types")

    if cats:
        cat_instruction = f'one of {json.dumps(sorted(cats))}'
    else:
        cat_instruction = (
            'a short lowercase phrase (1-3 words) describing the document type, '
            'e.g. "policy", "invoice", "clinical protocol", "trade confirmation", "sow"'
        )

    if sections:
        sec_instruction = f'one of {json.dumps(sorted(sections))}'
    else:
        sec_instruction = (
            'a short lowercase phrase describing the section structure, '
            'e.g. "clause", "table", "narrative", "exhibit", "schedule"'
        )

    return _CENTURY_ENRICH_PROMPT_TEMPLATE.format(
        cat_instruction=cat_instruction,
        sec_instruction=sec_instruction,
        filename=filename,
        preview=preview[:2000],
    )


def extract_document_tags_century(filename: str, preview: str, *, manifest: dict) -> dict[str, str]:
    """
    Call the agent model (resolved from manifest) for metadata enrichment.
    Returns allowed corpus tag keys only. Safe fallback to empty dict on any failure.
    """
    if not preview.strip():
        return {}
    import uuid
    from local_rag.providers.llm.century_http import resolve_agent_llm_from_manifest
    from local_rag.agent.logger import log_agent_response, log_agent_error
    import time

    request_id = str(uuid.uuid4())
    # MUST use _build_enrich_prompt — it injects manifest allowed_categories and allowed_section_types
    # into the prompt. Using the raw _CENTURY_ENRICH_PROMPT_TEMPLATE constant here would mean the
    # model has no guidance on valid taxonomy values and would hallucinate freely; the parser would
    # then drop all values silently, producing empty content_category and section_type on every doc.
    prompt = _build_enrich_prompt(filename, preview[:2000], manifest=manifest)
    t0 = time.perf_counter()
    try:
        llm_client = resolve_agent_llm_from_manifest(manifest)
        raw = llm_client.complete(system="", user=prompt, max_tokens=256)
        latency_ms = (time.perf_counter() - t0) * 1000
        tags = _parse_enrichment_json(raw)    # existing parser, already filters to allowed keys
        log_agent_response(
            task_type="metadata_enrich",
            request_id=request_id,
            raw=raw,
            latency_ms=latency_ms,
            parsed=tags,
        )
        return tags
    except Exception as exc:
        latency_ms = (time.perf_counter() - t0) * 1000
        log_agent_error(
            task_type="metadata_enrich",
            request_id=request_id,
            error=exc,
            latency_ms=latency_ms,
        )
        log.warning("  [enrich] Century Agent skipped for %s: %s", filename, exc)
        return {}


def enrich_chunk_payloads(filepath: Path, chunks: list[dict], *, manifest: dict) -> list[dict]:
    """
    Updated signature: receives manifest so the agent model is resolved from canvas selection.
    Routes to century_http provider if agent_model is configured, else falls back to legacy.
    """
    if not chunks or not is_enrich_metadata_enabled():
        return list(chunks)
    preview = read_document_preview(filepath)
    agent_model = (manifest or {}).get("retrieval", {}).get("agent_model", "").strip()
    if agent_model:
        tags = extract_document_tags_century(filepath.name, preview, manifest=manifest)
    else:
        tags = extract_document_tags(filepath.name, preview)  # legacy fallback
    if not tags:
        return list(chunks)
    tag_copy = dict(tags)
    return [{**item, "doc_tags": tag_copy} for item in chunks]
```

---

**Note on `_parse_enrichment_json` for the new tag fields:**

`content_category` and `section_type` must **not** be hardcoded enums in source — enterprises have
wildly different document taxonomies. Instead, valid values are configured in the project manifest
under `corpus.allowed_categories` and `corpus.allowed_section_types`. If not configured, the parser
accepts any non-empty ASCII string within a length limit (security gate only, no semantic gate).

This follows the same extensibility pattern already used by `corpus.allowed_tags` /
`resolve_allowed_corpus_tag_keys()` in `corpus_tags.py`.

```python
# In doc_enricher.py — value-level enforcement: format/length only, no hardcoded semantic allowlists

# Defaults — all overridable via corpus.agent.* in the project manifest.
# These are safe minimums, not performance ceilings. Operators raise them to fit their corpus.
_DEFAULT_VALUE_MAX_CHARS = 120        # covers long enterprise taxonomy names
_DEFAULT_ENTITY_MAX_COUNT = 10        # typical enterprise doc has 8-12 named entities
_DEFAULT_ENTITY_MAX_CHARS = 150       # covers "National Institute of Standards and Technology SP 800-53"
# Allowed characters: word chars, spaces, hyphens, slashes, dots (version refs),
# ampersands (R&D), parentheses (legal refs), colons (NIST SP 800-53: AC), apostrophes
_VALUE_SAFE_PATTERN = re.compile(r"^[\w\s\-/.,&():']+" + r"$")


def _resolve_agent_limit(manifest: dict | None, key: str, default: int) -> int:
    """
    Read corpus.agent.<key> from manifest. Falls back to default if not set.
    Operators raise these limits to fit their corpus — never hardcoded ceilings in code.
    """
    try:
        v = (manifest or {}).get("corpus", {}).get("agent", {}).get(key)
        if v is not None:
            return max(1, int(v))
    except (TypeError, ValueError):
        pass
    return default


def _resolve_allowed_values(manifest: dict | None, key: str) -> frozenset[str] | None:
    """
    Read corpus.allowed_<key> from manifest.
    Returns a frozenset of allowed values, or None if not configured (= accept any safe string).
    If the project defines allowed_categories: [policy, contract, technical], only those pass.
    If not defined, any safe string within length limit passes — no hardcoded list.
    """
    if not isinstance(manifest, dict):
        return None
    corpus = manifest.get("corpus") or {}
    raw = corpus.get(f"allowed_{key}")
    if not isinstance(raw, list) or not raw:
        return None
    return frozenset(str(v).strip().lower() for v in raw if str(v).strip())


def _safe_value(value: str, *, allowed: frozenset[str] | None, max_chars: int, fallback: str = "") -> str:
    """
    Enforce value safety:
    1. Length limit — prevents metadata bloat
    2. Character allowlist — prevents injection into downstream query filters
    3. If manifest defines allowed values, enforce that closed set; else accept any safe string

    max_chars is passed in by the caller (resolved from manifest in _parse_enrichment_json)
    so this function has no implicit dependency on the manifest variable.
    """
    v = str(value).strip()[:max_chars]
    if not _VALUE_SAFE_PATTERN.match(v):
        return fallback
    if allowed is not None and v.lower() not in allowed:
        return fallback   # reject if not in project-configured allowlist
    return v


# Inside the extended _parse_enrichment_json(raw, *, manifest=None):
# Resolve limits once here — _safe_value receives them as parameters (no manifest free variable).
_val_max_chars = _resolve_agent_limit(manifest, "value_max_chars", _DEFAULT_VALUE_MAX_CHARS)

#   content_category: validated against manifest allowlist, or any safe string if not configured
if "content_category" in out:
    allowed_cats = _resolve_allowed_values(manifest, "categories")
    safe = _safe_value(out["content_category"], allowed=allowed_cats, max_chars=_val_max_chars)
    if safe:
        out["content_category"] = safe
    else:
        del out["content_category"]   # drop if value fails safety check

#   section_type: same pattern
if "section_type" in out:
    allowed_sections = _resolve_allowed_values(manifest, "section_types")
    safe = _safe_value(out["section_type"], allowed=allowed_sections, max_chars=_val_max_chars)
    if safe:
        out["section_type"] = safe
    else:
        del out["section_type"]

#   entity_mentions: list → individual indexed fields (entity_0 … entity_N-1)
#   Stored as separate metadata fields so each entity is individually filterable
#   via the active vector backend (pgvector JSONB, Chroma metadata, Qdrant payload).
#   "entity_mentions" as a comma-joined blob cannot be exact-match queried per entity
#   on any backend.
raw_entities = parsed.get("entity_mentions")
if isinstance(raw_entities, list):
    max_count = _resolve_agent_limit(manifest, "entity_max_count", _DEFAULT_ENTITY_MAX_COUNT)
    max_chars = _resolve_agent_limit(manifest, "entity_max_chars", _DEFAULT_ENTITY_MAX_CHARS)
    entities = [
        str(e).strip()[:max_chars]
        for e in raw_entities
        if str(e).strip() and _VALUE_SAFE_PATTERN.match(str(e).strip()[:max_chars])
    ][:max_count]
    for i, entity in enumerate(entities):
        out[f"entity_{i}"] = entity   # entity_0, entity_1, … individually queryable
```

**Full manifest configuration (all fields optional — omit any to use the default):**
```yaml
corpus:
  allowed_tags: [team, doc_year, corpus_type, business_unit]   # existing
  allowed_categories:           # omit = accept any safe string; set = closed enum for this project
    - policy
    - pricing
    - contract
    - technical
    - compliance
    - hr
    - vendor
    - legal
    - audit
    - rfp_response
    - sow
  allowed_section_types:        # omit = accept any safe string; set = closed enum for this project
    - clause
    - table
    - narrative
    - appendix
    - form
    - exhibit
  agent:
    entity_max_count: 10        # raise for corpora with dense named-entity references
    entity_max_chars: 150       # raise for long regulatory/standard names
    value_max_chars: 120        # raise for long enterprise taxonomy names

retrieval:
  agent_model: "century-agent"
  adaptive:
    intent_classification: "auto"

  # Intent vocabulary — MUST be defined per project to match the document domain.
  # The code ships domain-neutral defaults (lookup, extraction, synthesis, comparison, analysis).
  # RFP projects add: gap_analysis, compliance, vendor_evaluation
  # Legal projects add: contract_review, due_diligence, litigation_support
  # HR projects add: policy_lookup, benefit_query, onboarding
  # Finance projects add: reporting, audit, risk_assessment
  # Define what your users actually ask, not what sounds complete.
  intent_types:
    - lookup
    - extraction
    - synthesis
    - comparison
    - analysis
  fallback_intent: "lookup"         # must be a value in intent_types above
  max_subqueries: 6                 # retrieval budget — raise for complex analytical corpora
  intent_decompose_threshold: 0.6   # lower = more aggressive; raise = more conservative
  intent_timeout_s: 8.0             # tight — on the critical query path
  intent_classify_prompt: ""        # empty = use code default with manifest intent_types injected
  decompose_prompt: ""

ingest:
  enrich_metadata: true
  enrich_timeout_s: 30.0            # relaxed — background per-document, not blocking a query
```

**Operational guidance:**
- `intent_types`: This is the most important config. Start with the 5 neutral defaults, then add domain terms as users report misclassification. Do not add terms speculatively — only add what users actually query.
- `max_subqueries`: Start at 6. For HR/policy corpora (simple lookups), lower to 2-3. For audit/analysis corpora (complex multi-part queries), raise to 8-10.
- `intent_decompose_threshold`: 0.6 is conservative. If you see high-confidence correct classifications being decomposed badly, raise to 0.75. If complex queries are not being decomposed at all, lower to 0.5.
- `intent_timeout_s`: 8 seconds on the query path. If p99 latency of the agent endpoint exceeds 6s, either raise this or disable intent classification for that pipeline with `intent_classification: "off"`.
- `allowed_categories` / `allowed_section_types`: Omit for unstructured corpora. Define them when retrieval needs reliable document-type filtering. The admin adds values as the document taxonomy grows — no code change.

---

### 4K. Ingest call site — pass `manifest` to `enrich_chunk_payloads()` (all backends)

**This fix is backend-agnostic.** The enrichment call site must pass `manifest` regardless
of whether the active vector backend is pgvector, Chroma, or Qdrant. The enrichment step
runs before any data reaches the vector store — it operates on the chunk payloads in memory.

**Why this was missing from the original plan:**
Without this change, `enrich_chunk_payloads` never receives the manifest, so `agent_model`
is never read, the century agent path never fires, and all documents fall back to the legacy
4-tag enrichment regardless of canvas configuration — on every backend.

**Where the call site lives:**

The ingest pipeline routes through a shared `ingest_parsed_file()` function. The exact
file depends on the active backend, but the enrichment call happens before backend
divergence — in the shared pre-persistence layer:

```
build_database()                        build_db.py
  → execute_ingest_pipeline()           build_db_flow.py
    → _ingest_into_collection()         build_db_flow.py
      → run_staged_file_ingest()        build_db_run.py
        → ingest_parsed_file()          chroma_persist.py  ← Chroma path
          OR                            (pgvector/qdrant use equivalent in their path)
        → enrich_chunk_payloads()       doc_enricher.py    ← called here, before backend
```

**The change — same fix applies at every call site that reaches `enrich_chunk_payloads`:**

```python
# Current (all backends):
parsed_chunks = enrich_chunk_payloads(filepath, parsed_chunks)

# Updated (all backends):
parsed_chunks = enrich_chunk_payloads(filepath, parsed_chunks, manifest=manifest)
```

`manifest` is available via the ingest context (`ctx`) passed through from `build_database()`.
It must be threaded down to every call site that invokes `enrich_chunk_payloads` — one per
backend path. Verify all paths are covered before marking Phase 3 complete:

```
grep -rn "enrich_chunk_payloads" src/local_rag/ingest/
```

Every match must pass `manifest=manifest`. Any match that does not is a backend-specific
gap that will silently fall back to legacy 4-tag enrichment on that backend.

---

### 4J. `src/local_rag/ingest/corpus_tags.py`
**Change:** Add new taxonomy tag keys so enricher output is accepted by `merge_corpus_tags_into_meta`.

```python
# In ALLOWED_CORPUS_TAG_KEYS frozenset (line 9-14), add new keys:
ALLOWED_CORPUS_TAG_KEYS: Final[frozenset[str]] = frozenset({
    "team",
    "doc_year",
    "corpus_type",
    "business_unit",
    "content_category",    # NEW — validated against corpus.allowed_categories if configured
    "section_type",        # NEW — validated against corpus.allowed_section_types if configured
    # NOTE: "entity_mentions" is intentionally NOT added here.
    # Entities are stored as individual fields entity_0, entity_1, … by _parse_enrichment_json
    # so each entity is independently filterable via the active vector backend's metadata filter:
    #   pgvector  — JSONB field exact-match via filters_pgvector.py
    #   Chroma    — metadata dict exact-match via filters_chroma.py
    #   Qdrant    — payload field exact-match via filters_qdrant.py
    # All three backends support per-field exact-match filtering. A comma-joined blob cannot
    # be queried per entity on any backend.
    # Adding "entity_mentions" to this set would cause the legacy path to store the blob format;
    # the indexed format (entity_N) and the blob format are incompatible for filtering on all backends.
    # Dynamic keys entity_0…entity_N are written directly in _parse_enrichment_json and do not
    # need to appear in ALLOWED_CORPUS_TAG_KEYS — they are safe because the parser generates them,
    # not the LLM. The LLM only produces the entity_mentions list; the parser controls the keys.
})
```

**Schema migration note:** Existing indexed documents that were enriched with the legacy path may have no entity fields. New ingests will produce `entity_0`, `entity_1`, etc. To query entities reliably, filter on `entity_0` (the highest-confidence entity) or use a re-ingest of the corpus to backfill. This is a one-time migration cost.

---

## 5. Model Catalog Registration

Register every LLM you want to make available for agent tasks via the existing admin API.
**The URL lives only in the catalog row — never in source code.**
You can register as many rows as you need and switch between them from the canvas.

**Register the Lambda Labs endpoint (initial row):**
```http
POST /api/admin/models/catalog
Content-Type: application/json

{
  "repo_id": "century-agent",
  "display_name": "Century Agent (Lambda Labs)",
  "model_class": "online_llm",
  "base_url": "https://dev-mlaa-g7-product.excelacom.in/",
  "endpoint": "centuryAgents/getLlmResponse/",
  "provider_tag": "century_http",
  "role": "chat",
  "tier": "enterprise",
  "status": "active",
  "start_download": false
}
```

**Register any other ONLINE_LLM (e.g. a different endpoint later):**
```http
POST /api/admin/models/catalog
{
  "repo_id": "any-other-llm",
  "model_class": "online_llm",
  "base_url": "https://other-endpoint.example.com/",
  "endpoint": "v1/generate",
  "provider_tag": "century_http",
  ...
}
```

The canvas "Agent Model" dropdown is populated by `GET /api/builder/models?role=chat`, which returns
all active `ONLINE_LLM` catalog rows. The user selects one; the `repo_id` is stored in the manifest.
To switch models: pick a different row in the canvas and save — no redeployment required.

---

## 6. Per-Task Prompt Specifications

Each task has exactly one prompt. They are defined as module-level constants in their respective files
(overridable via manifest prompt files — see Section 8).

| Task | Module | Constant | Max tokens | Returns |
|---|---|---|---|---|
| Intent classification | `retrieval/intent_classifier.py` | `INTENT_CLASSIFY_PROMPT` | 256 | JSON object |
| Query decomposition | `retrieval/intent_classifier.py` | `DECOMPOSE_PROMPT` | 512 | JSON array |
| Metadata enrichment | `ingest/doc_enricher.py` | `_CENTURY_ENRICH_PROMPT` | 256 | JSON object |
| Answer generation | `generation/pipeline.py` (existing) | manifest prompt file | 4096 | Plain text |

**Prompt override path (manifest):**
```yaml
generation:
  prompts:
    answer_system_file: system_prompt.txt
    user_template_file: user_template.txt
retrieval:
  intent_classify_prompt: ""    # empty = use code default
  decompose_prompt: ""          # empty = use code default
```

---

## 7. Dedicated Audit Logger Specification

**File:** `src/local_rag/agent/logger.py` (see Section 3C)

**Log location:** `{LOG_DIR}/agent/century_agent.jsonl`

**Event types and their fields:**

```
event: "request"
  ts, event, task_type, request_id, url

event: "response"
  ts, event, task_type, request_id, latency_ms, success=true,
  raw_chars, raw_preview (truncated to 1000 chars), parsed (structured summary)

event: "error"
  ts, event, task_type, request_id, latency_ms, success=false,
  error_type, error_message, context

event: "parse_failure"
  ts, event, task_type, request_id, reason, raw_preview
```

**What is NEVER logged:**
- Full prompt text (prompt is sent to the endpoint, not logged — only `task_type` identifies it)
- API keys or auth tokens
- PII from document content
- Raw retrieved context

**Rotation:** 10 MB per file, 5 backups — `century_agent.jsonl.1` through `.5`

**Isolation guarantees:**
- `propagate = False` — zero bleed into `smartd` main logger
- Separate `logging.Logger` instance with dedicated `RotatingFileHandler`
- No shared handlers with main app

---

## 8. Manifest & Canvas Wiring

### New canvas blocks

**1. `agent_default` block** — model picker (same as `embedding_default` and `rerank_default`)

| Canvas element | Field | Stored as | API |
|---|---|---|---|
| "Agent Model" dropdown | `model_id` | `blocks.agent_default.model_id` | `GET /api/builder/models?role=chat` |

When saved, `compiler_blocks.py` writes:
```yaml
retrieval:
  agent_model: "century-agent"   # the repo_id the user picked
```

**2. `intent_classifier` block** — on/off toggle for intent classification

Dragging it onto the canvas sets `retrieval.intent_classification_mode = "on"`.
Removing it sets the mode back to `"auto"`.

### Manifest fields (kb.project.yaml)
```yaml
retrieval:
  agent_model: "century-agent"        # ← set by "Agent Model" dropdown in canvas
  adaptive:
    intent_classification: "auto"     # auto|on|off — driven by intent_classifier block
  intent_classify_prompt: ""          # optional override, empty = use code default
  decompose_prompt: ""                # optional override, empty = use code default

ingest:
  enrich_metadata: true               # existing field — enables agent enrichment
```

### New file: `src/local_rag/design/compiler_blocks.py` additions
Following the same pattern as `model_block_to_slice()` for embedding/reranker:

```python
BLOCK_AGENT_DEFAULT = "agent_default"   # add to schema.py constants

def agent_block_to_manifest_slice(blocks: dict) -> dict:
    """Extract agent model selection from design blocks and write to manifest slice."""
    agent_block = blocks.get(BLOCK_AGENT_DEFAULT) or {}
    agent_model_id = str(agent_block.get("model_id") or "").strip()
    if not agent_model_id:
        return {}
    return {"retrieval": {"agent_model": agent_model_id}}
```

### New entry in `BlockInspector.jsx` BLOCK_FIELDS:
```javascript
agent_default: [
  { key: 'model_id', label: 'Agent Model', type: 'model', role: 'chat' }
]
```
The existing `type: 'model'` renderer already calls `GET /api/builder/models?role={role}` and
renders the dropdown — no new UI component needed.

### Data flow: model selection → runtime
```
Canvas "Agent Model" dropdown (role=chat → lists all active ONLINE_LLM rows)
  → user selects "century-agent"
  → blocks.agent_default.model_id = "century-agent"
  → PUT /api/builder/platform/design
  → compiler_blocks.agent_block_to_manifest_slice()
  → kb.project.yaml: retrieval.agent_model = "century-agent"
  → runtime: resolve_agent_llm_from_manifest(manifest)
  → get_catalog_row_by_repo_id("century-agent", ONLINE_LLM)
  → CenturyHttpLLM(base_url=row.base_url, endpoint=row.endpoint)
```

### Data flow: intent_classifier block → runtime
```
Canvas "intent_classifier" block added
  → pipeline_compile.py: sets retrieve.intent_classification_mode = "on"
  → loader_retrieval_env.py: exports INTENT_CLASSIFICATION_MODE=on
  → config_builder.py: parses into RetrievalConfig.intent_classification_mode
  → execute_retrieval_pipeline(): _intent_classification_enabled() returns True
  → classify_query_intent() called → CenturyHttpLLM.complete()
  → IntentResult always returned (live: source="llm"/"cache", degraded: source="fallback")
  → intent_result.intent_type drives routing; intent_result.confidence gates decomposition
```

---

## 9. Configuration Fields

| Field | Location | Env Var | Default | Values | Set by |
|---|---|---|---|---|---|
| `agent_model` | `manifest retrieval.agent_model` | — | `""` | repo_id string | Canvas "Agent Model" dropdown |
| `intent_classification_mode` | `RetrievalConfig` | `INTENT_CLASSIFICATION_MODE` | `"auto"` | `auto\|on\|off` | Canvas intent_classifier block |
| `intent_decompose_threshold` | `RetrievalConfig` | `INTENT_DECOMPOSE_THRESHOLD` | `0.6` | float 0.0–1.0 | Manifest — confidence below this = no decomposition |
| `intent_timeout_s` | `RetrievalConfig` | `INTENT_TIMEOUT_S` | `8.0` | float seconds | Manifest — tight: on critical query path |
| `intent_types` | Manifest `retrieval.intent_types` | — | 5 neutral defaults | list of strings | Admin defines project domain vocabulary |
| `fallback_intent` | Manifest `retrieval.fallback_intent` | — | `"lookup"` | string in intent_types | Admin — posture used when classifier fails |
| `intent_cache_ttl_s` | Manifest `retrieval.intent_cache_ttl_s` | — | `300.0` | float seconds (0 = disable) | Manifest — matches LLM prompt cache TTL |
| `max_subqueries` | Manifest `retrieval.max_subqueries` | — | `6` | int ≥ 1 | Manifest — retrieval budget per query |
| `intent_classify_prompt` | `RetrievalConfig` | — | `""` | prompt string | Manifest override — injects domain context |
| `decompose_prompt` | `RetrievalConfig` | — | `""` | prompt string | Manifest override |
| `enrich_timeout_s` | `IngestConfig` | `ENRICHMENT_TIMEOUT_S` | `30.0` | float seconds | Manifest — relaxed: background per-doc |
| `enrich_metadata` | `IngestConfig` | `INGEST_ENRICH_METADATA` | `false` | `true\|false` | Manifest |
| `corpus.agent.entity_max_count` | Manifest | — | `10` | int | Per-project corpus config |
| `corpus.agent.entity_max_chars` | Manifest | — | `150` | int | Per-project corpus config |
| `corpus.agent.value_max_chars` | Manifest | — | `120` | int | Per-project corpus config |
| `corpus.allowed_categories` | Manifest | — | `[]` (any safe string) | list of strings | Admin defines project taxonomy |
| `corpus.allowed_section_types` | Manifest | — | `[]` (any safe string) | list of strings | Admin defines project taxonomy |
| `base_url` | Model catalog row | — | — | URL string | Admin catalog API |
| `endpoint` | Model catalog row | — | — | path string | Admin catalog API |
| `provider_tag` | Model catalog row | — | `"century_http"` | provider identifier | Admin catalog API |
| `agent_query_budget_s` | `RetrievalConfig` | `AGENT_QUERY_BUDGET_S` | `8.0` | float seconds | Manifest — shared deadline for classifier + decomposer combined |

**Notes on shared deadline (`agent_query_budget_s`):**
`intent_timeout_s` was the per-call timeout. `agent_query_budget_s` is the wall-clock budget for both serial LLM calls on the query path. Set it to the maximum acceptable latency contribution of the agent layer before retrieval starts. At `8.0s`: if classification takes 7.5s, decomposition gets 0.5s. Exceeding the budget causes decomposition to be skipped (not query failure — still falls back to single-query retrieval). Tune lower for latency-sensitive deployments; raise only if the agent endpoint is consistently slow on complex queries.

---

## 10. Implementation Sequence

```
Phase 1 — Foundation (no pipeline changes yet)
  1. Create src/local_rag/agent/__init__.py
  2. Create src/local_rag/agent/logger.py                   [3C]
  3. Create src/local_rag/providers/llm/century_http.py      [3A]
  4. Modify providers/llm/factory.py — register provider     [4A]
  5. Register catalog row via admin API                      [5]
  → Verify: unit test that CenturyHttpLLM.complete() calls endpoint and logs

Phase 2 — Retrieval Intent Layer
  6. Modify core/rag_config.py — add 3 new RetrievalConfig fields  [4E]
  7. Create retrieval/intent_classifier.py                   [3D]
  8. Modify retrieval_execute_phases.py — RetrievalPlan + insertion point  [4B, 4C]
  9. Modify retrieval/__init__.py — RetrievalMetadata fields  [4D]
  10. Modify design/pipeline_topology.py — add optional block [4F]
  11. Modify design/pipeline_compile.py — block activation   [4G]
  12. Modify project/loader_retrieval_env.py — env mapping   [4H]
  → Verify: query with intent_classification_mode=on runs classifier,
            logs appear in century_agent.jsonl, metadata in response

Phase 3 — Ingest Enrichment Layer
  13. Modify ingest/corpus_tags.py — add 3 new tag keys      [4J]
  14. Modify ingest/doc_enricher.py — century agent path     [4I]
  → Verify: ingest with enrich_metadata=true calls Century Agent,
            tags appear in chunk metadata, logs appear in century_agent.jsonl

Phase 4 — Canvas UI (separate UI work)
  15. Add BLOCK_AGENT_DEFAULT = "agent_default" to design/schema.py constants
  16. Add agent_block_to_manifest_slice() in compiler_blocks.py
  17. Add agent_default entry to BlockInspector.jsx BLOCK_FIELDS (type: 'model', role: 'chat')
      — the existing model dropdown renderer already handles role=chat via /api/builder/models
  18. Add intent_classifier block to pipeline canvas optional blocks palette
  → Verify: selecting a different ONLINE_LLM row in the dropdown and saving
             changes retrieval.agent_model in kb.project.yaml
```

---

## Key Design Decisions

| Decision | Choice | Reason |
|---|---|---|
| **Model selection** | Canvas dropdown → `manifest.retrieval.agent_model` → `get_catalog_row_by_repo_id()` | Same pattern as embedding/reranker; swap any LLM from UI with zero code change |
| **Provider instantiation** | `resolve_agent_llm_from_manifest(manifest)` — routes by `provider_tag` | `century_http` → `CenturyHttpLLM`; everything else → `CatalogBoundLLM` via `llm_generation_context` |
| **Standard provider injection** | `CatalogBoundLLM` wraps `llm_generation_context` | Existing mechanism used by `AnthropicLLM`; injects catalog credentials without touching global config |
| **Prompt storage** | Module constants, overridable via manifest | Sensible defaults ship with code; manifest can override per-project |
| **Enrichment routing** | `agent_model` present in manifest → century path, else legacy | Graceful degradation when no agent model is configured |
| **Intent vocabulary** | `retrieval.intent_types` in manifest — project defines domain terms, code ships neutral defaults | No RFP-specific terms in code; legal/HR/finance/RFP all configure their own vocabulary |
| **Intent fallback** | `classify_query_intent()` always returns `IntentResult` (never `None`, never raises) | Fail-operational: fallback posture is project-configured, not a silent code default |
| **Decompose fallback** | On LLM failure: `[]` subqueries → single-query baseline. Regex decomposer removed entirely | Regex only caught "and"/";"/`?` — silently failed on all real enterprise queries |
| **Max subqueries** | `retrieval.max_subqueries` in manifest (default 6) | Retrieval budget is a project decision — audit corpora need more than RFP corpora |
| **Enrichment defaults** | No hardcoded category list; open-form description when manifest has no allowlist | Code has no opinion on what enterprise document types exist |
| **Log isolation** | `propagate=False`, dedicated `RotatingFileHandler` | Zero bleed into main `smartd` logger |
| **URL storage** | Admin catalog API only — never in source | URL/endpoint changes require no redeployment |
| **Single LLM resolve per query** | `resolve_agent_llm_from_manifest()` called once in `execute_retrieval_pipeline`, client passed down | Avoids double DB catalog lookup + key decrypt per query at scale |
| **Shared query deadline** | One `agent_query_budget_s` clock passed to classifier and decomposer | Prevents two serial 8s timeouts (16s worst case) on the critical query path |
| **Sync path** | `CatalogBoundLLM.complete()` uses `asyncio.run(complete_async())` | Matches `AnthropicLLM` and `OpenAICompatLLM` exactly — `generate_sync()` does not exist in `local_rag.llm` |
| **URL sanitisation in audit log** | Strip query params before logging URL | Guards against token-in-URL auth patterns (AWS API GW, Azure APIM) appearing in log files |
| **Manifest-versioned intent cache** | Cache key includes hash of `manifest.retrieval` section | Any manifest change (intent_types, thresholds) automatically invalidates stale cache — no explicit flush needed |
| **entity_mentions as indexed fields** | `entity_0`, `entity_1`, … never `entity_mentions` blob | Each entity is independently filterable on all backends (pgvector JSONB, Chroma metadata, Qdrant payload); comma-joined blob cannot be exact-match queried on any backend |
| **Retry on transient HTTP errors** | 1 immediate retry on 5xx/connection; no retry on 4xx; surface 429 immediately | Resilient to momentary endpoint hiccups without masking rate-limit or client errors |

---

## 11. Enterprise Hardening — Known Gaps and Mitigations

This section documents issues identified during enterprise review that are addressed by changes in
this plan. Each entry references where the fix appears.

### Fixed — Critical bugs (would fail on first integration test)

**Bug 1 — Enrichment prompt used wrong constant (empty taxonomy output)**
- **Root cause:** `extract_document_tags_century` called the raw `_CENTURY_ENRICH_PROMPT_TEMPLATE`
  constant instead of `_build_enrich_prompt()`. The manifest `allowed_categories` and
  `allowed_section_types` were never injected into the prompt; the parser would drop all
  hallucinated values silently → `content_category` and `section_type` empty on every document.
- **Fix:** Section 4I call site updated to use `_build_enrich_prompt(filename, preview, manifest=manifest)`.

**Bug 2 — `_safe_value` referenced `manifest` as a free variable (runtime NameError)**
- **Root cause:** `_safe_value()` called `_resolve_agent_limit(manifest, ...)` but `manifest` was a
  local in `_parse_enrichment_json`, not a parameter of `_safe_value`. First call with any non-empty
  value would raise `NameError: name 'manifest' is not defined`.
- **Fix:** `_safe_value` signature changed to accept `max_chars: int` directly. Caller resolves the
  limit once in `_parse_enrichment_json` and passes it in.

**Note — `CatalogBoundLLM.complete()` uses `asyncio.run()` (matches existing codebase pattern)**
- **Verified:** `AnthropicLLM.complete()` and `OpenAICompatLLM.complete()` both use
  `asyncio.run(self.complete_async(...))`. `generate_sync()` does not exist in `local_rag.llm`.
  `asyncio.run()` is the established sync pattern in this codebase.
- `CatalogBoundLLM.complete()` mirrors this exactly — no deviation from the existing pattern.
- The `asyncio.run()` concern only applies if a caller invokes `complete()` from within an already-
  running event loop. Since `classify_query_intent` and `decompose_query` are called synchronously
  from `execute_retrieval_pipeline` (which is itself sync), this is not a live issue on the current
  query path. If the retrieval pipeline ever becomes async, both the existing providers and
  `CatalogBoundLLM` would need updating together.

### Fixed — Architectural gaps (production-degrading at scale)

**Gap 1 — Double catalog lookup per query**
- **Root cause:** `resolve_agent_llm_from_manifest()` was called once inside the intent block and
  again inside `build_retrieval_plan` for decomposition — two DB lookups + two key decrypts per query.
- **Fix:** Client resolved once in `execute_retrieval_pipeline`, passed as `agent_llm_client` to
  `build_retrieval_plan`. The fallback inside `build_retrieval_plan` (if client is None) remains for
  callers that invoke it directly without going through `execute_retrieval_pipeline`.

**Gap 2 — No shared deadline across serial agent calls**
- **Root cause:** Each LLM call on the query path had an independent `intent_timeout_s = 8s`. Two
  serial calls (classify + decompose) could consume 16s before retrieval began.
- **Fix:** `agent_query_budget_s` is a single wall-clock budget computed as a monotonic deadline
  in `execute_retrieval_pipeline`. Both classifier and decomposer receive the same deadline; the
  remaining budget shrinks as the first call consumes it.

**Gap 3 — Intent cache key not manifest-version-aware**
- **Root cause:** Cache key was `project_id + sorted(intent_types) + query`. If an admin changed
  `fallback_intent`, `intent_decompose_threshold`, or any other retrieval config, cached results
  would be served stale until TTL expiry — wrong routing posture silently applied.
- **Fix:** Cache key includes `SHA256(manifest.retrieval)[:16]`. Any change to the retrieval section
  of the manifest produces a different key; stale entries expire naturally on next miss.

**Gap 4 — URL logging may expose token-in-URL auth**
- **Root cause:** `log_agent_request` logged `url=self._url` verbatim. If the endpoint uses query-
  parameter auth (AWS API GW `?api_key=`, Azure APIM `?subscription-key=`), the token appeared in
  `century_agent.jsonl` in plaintext.
- **Fix:** `_sanitize_url_for_log()` strips all query params before logging. The logged URL retains
  scheme, host, and path only.

**Gap 5 — `entity_mentions` key conflict between old and new parser**
- **Root cause:** Adding `entity_mentions` to `ALLOWED_CORPUS_TAG_KEYS` would cause the legacy path
  to store a comma-joined blob, while the new path stores `entity_0`, `entity_1`, etc. The two
  schemas are incompatible for per-entity filtering on any backend.
- **Fix:** `entity_mentions` is NOT added to `ALLOWED_CORPUS_TAG_KEYS`. The new indexed fields
  (`entity_N`) are generated by the parser directly — the LLM never controls the key names.

### Remaining gaps — require separate implementation work

**Gap 6 — No circuit breaker on agent LLM path**
- **Risk:** A degraded or slow Century Agent endpoint causes every query to wait `agent_query_budget_s`
  before falling back. At 100 concurrent queries, 100 threads are blocked for the full timeout duration.
- **Mitigation until implemented:** Operators should set `intent_classification: "off"` in the manifest
  if the endpoint is known to be degraded. Monitor `century_agent.jsonl` error rate.
- **Target implementation:** A project-level circuit breaker (open after N consecutive failures in
  T seconds, half-open probe after cooldown). Suggested location: `src/local_rag/agent/circuit_breaker.py`.

**Gap 7 — Multi-worker intent cache isolation**
- **Risk:** In a Gunicorn deployment with N workers, each worker maintains its own `_intent_cache`.
  Cache invalidation after a manifest change requires all workers to independently expire their caches
  (no cross-worker flush). The manifest-hash fix (Gap 3) makes this correct but not observable.
- **Mitigation:** The manifest-hash cache key means workers serve consistent results — they may each
  warm their own cache independently, but they will not serve stale results. For high-throughput
  deployments where redundant LLM calls are costly, consider an optional Redis-backed cache layer
  keyed on the same hash.
- **Acceptable as-is** for deployments where per-worker warm-up cost (at most one LLM call per query
  per worker after a manifest change) is not a concern.

---

## 12. Autonomous Taxonomy Management

> **Why this section exists:** The original plan stored `allowed_categories` and `allowed_section_types`
> in `kb.project.yaml`. That means only a developer with codebase access can change the taxonomy.
> Org admins cannot. For enterprise deployments this is a hard blocker — document types grow
> continuously and no org admin should need a developer to add "treasury circular" to a list.
>
> This section replaces the YAML-based taxonomy with a fully autonomous, DB-backed system that
> grows during ingest itself, requires no manual YAML editing, and keeps labels consistent
> over the long run even as the LLM changes.

---

### 12.1 Core Design Principle

**The LLM is a signal generator, not a taxonomy authority.**

The LLM reads a document and returns a raw label: `"master service agreement"`. That raw label
is never stored directly. A deterministic resolution engine converts it to a canonical value
from an approved list. The LLM cannot drift the taxonomy — it can only produce input to the
resolver. The resolver's output is always one of the approved canonicals, or `"__unclassified"`.

```
LLM output (non-deterministic, drifts over time)
        ↓
Resolution Engine (deterministic, consistent)
        ↓
Canonical value (stable, filterable, owned by the project)
```

---

### 12.2 What Changes From the Original Plan

| Original plan | This section replaces with |
|---|---|
| `corpus.allowed_categories` in YAML manifest | `taxonomy_canonicals` DB table — admin-editable via canvas UI |
| `corpus.allowed_section_types` in YAML manifest | Same DB table, `field=section_type` partition |
| Parser drops unknown values silently | Resolution engine maps unknown values to canonical or stages them |
| Admin edits YAML to add new categories | Admin approves suggested canonicals in canvas — no YAML, no code |
| Static list defined upfront | List grows autonomously from the corpus as new document types arrive |

The parser enforcement (iterate allowlist, not LLM keys) is unchanged. The allowlist source
changes from YAML to DB.

---

### 12.3 New Database Tables

**`taxonomy_canonicals`** — the approved list, replaces YAML allowed_categories/allowed_section_types

```sql
CREATE TABLE taxonomy_canonicals (
    id           SERIAL PRIMARY KEY,
    project_id   TEXT NOT NULL,
    field        TEXT NOT NULL,        -- "content_category" or "section_type"
    canonical    TEXT NOT NULL,        -- approved value: "contract", "pricing", etc.
    embedding    BLOB,                 -- stored embedding vector for similarity resolution
    created_at   TIMESTAMP,
    approved_by  TEXT,                 -- "admin:<user_id>", "auto:similarity", "auto:llm"
    UNIQUE (project_id, field, canonical)
);
```

**`taxonomy_mappings`** — historical resolution cache (every past decision stored here)

```sql
CREATE TABLE taxonomy_mappings (
    id              SERIAL PRIMARY KEY,
    project_id      TEXT NOT NULL,
    field           TEXT NOT NULL,
    raw_value       TEXT NOT NULL,     -- what the LLM returned: "master service agreement"
    canonical       TEXT NOT NULL,     -- what it resolved to: "contract"
    resolved_by     TEXT NOT NULL,     -- "exact_match"|"similarity"|"llm_arbitration"|"admin"
    confidence      FLOAT,
    hit_count       INT DEFAULT 1,     -- incremented every time this mapping is reused
    created_at      TIMESTAMP,
    UNIQUE (project_id, field, raw_value)
);
```

**`taxonomy_pending`** — raw values that could not be resolved, waiting for admin decision

```sql
CREATE TABLE taxonomy_pending (
    id              SERIAL PRIMARY KEY,
    project_id      TEXT NOT NULL,
    field           TEXT NOT NULL,
    raw_value       TEXT NOT NULL,
    document_count  INT DEFAULT 1,     -- how many docs produced this value
    suggested       TEXT,              -- nearest canonical suggestion (if any)
    suggested_score FLOAT,
    created_at      TIMESTAMP,
    UNIQUE (project_id, field, raw_value)
);
```

---

### 12.4 Resolution Engine — 5-Tier Architecture

**File:** `src/local_rag/agent/taxonomy_resolver.py`

Every raw LLM value passes through this engine during ingest. The engine never blocks ingest —
it always produces an output (canonical or `"__unclassified"`). It runs synchronously inside
`extract_document_tags_century()` after the LLM call.

```
Tier 1 — Exact match against taxonomy_mappings table (O(1) DB lookup)
  raw_value in mappings → return canonical immediately, increment hit_count
  → covers ~80% of cases after first few hundred documents

Tier 2 — Semantic similarity against taxonomy_canonicals embeddings
  embed(raw_value) → cosine similarity against all canonical embeddings for this project
  similarity > 0.85 → auto-map, write to taxonomy_mappings, return canonical
  → covers most synonym/paraphrase variants the LLM produces

Tier 3 — LLM arbitration with closed prompt (only fires for 0.65–0.85 similarity)
  Prompt is CLOSED — LLM must choose from the canonical list, cannot invent:
    "Choose exactly one from: {canonicals}. Document type: '{raw_value}'. One word only."
  LLM responds → write to taxonomy_mappings (resolved_by="llm_arbitration"), return canonical
  → handles ambiguous zone where two canonicals are plausible

Tier 4 — Novel type accumulation (similarity < 0.65 AND LLM said "none")
  Write to taxonomy_pending, increment document_count
  Return "__unclassified" — document is fully indexed, taxonomy tag is blank
  When document_count reaches PENDING_THRESHOLD (default 5):
    → trigger auto-proposal to canvas (see 12.5)

  PENDING_THRESHOLD = 5:
    Singletons are noise (one misfiled document, OCR error, test file).
    Signal requires at least 5 documents of the same type before surfacing.
    Admins should not see every anomaly — only patterns.
```

**Critical pattern — closed arbitration prompt:**

```python
# OPEN (dangerous — LLM invents new values):
"What category is this document?"

# CLOSED (safe — LLM chooses from your list only):
"You are a document classifier. Choose exactly one category from this list: {canonicals}.
 Document description: '{raw_value}'.
 Rules: Return ONLY one word from the list above. If none fit, return '__none__'."
```

The LLM cannot introduce new values through the arbitration path. It either maps to an
existing canonical or signals that a new one is needed.

---

### 12.5 Ingest-Time Taxonomy Flow (Auto-Ingest Safe)

This replaces the original per-document enrichment path. Runs during ingest, no human needed.

```
Document arrives (2AM auto-ingest pipeline, no human watching)
        ↓
LLM enricher → raw label: "master service agreement"
        ↓
TaxonomyResolver.resolve(raw_value, field="content_category", project_id)
        ↓
  Tier 1: taxonomy_mappings hit? → YES (after first resolution) → "contract" ✓
  Tier 1: NO (first time ever) → Tier 2
        ↓
  Tier 2: embed raw_value, cosine sim vs canonicals
          sim("master service agreement", "contract") = 0.91 > 0.85
          → auto-map → write mapping → "contract" ✓
        ↓
  Tier 2: sim < 0.85 → Tier 3
        ↓
  Tier 3: closed LLM prompt → chooses "contract" ✓
        ↓
  Tier 3: LLM says "__none__" or low confidence → Tier 4
        ↓
  Tier 4: write to taxonomy_pending, document_count++
          return "__unclassified"
          if document_count >= 5: flag for canvas proposal
        ↓
Canonical stored on all chunks from this document
Ingest continues — never blocked
```

**Result after a night of 500 auto-ingested documents:**

```
~490 documents — fully tagged (Tier 1/2/3 resolved)
~ 10 documents — "__unclassified" (genuinely new types)
   5 documents — "board resolution" × 5 → auto-proposal triggered
   5 documents — "treasury circular" × 5 → auto-proposal triggered
```

---

### 12.6 Canvas UI — Taxonomy Management Panel

**No YAML. No developer. Org admin manages everything here.**

Three views in the canvas settings panel:

**View 1 — Approved Taxonomy (the canonical list)**
```
Content Categories                    Section Types
─────────────────────────────────     ─────────────────────────
contract          (429 docs)  [✕]     clause          (1,203) [✕]
pricing           (234 docs)  [✕]     table           (892)   [✕]
hr_policy         (187 docs)  [✕]     narrative       (654)   [✕]
compliance        (156 docs)  [✕]     appendix        (341)   [✕]
                              [+ Add]                          [+ Add]
```

Admin clicks `[+ Add]` → types "audit" → hits Save → system immediately:
1. Writes to `taxonomy_canonicals`
2. Embeds "audit" and stores the embedding
3. New canonical is live for all future ingests with no redeployment

**View 2 — Pending Review (from Tier 4)**
```
Pending Taxonomy — 2 new types found across 10 documents

  "board resolution"   8 docs   Nearest: compliance (0.71)
    [ Map to: compliance ▼ ]  [ New canonical: "board_resolution" ]  [ Skip ]

  "treasury circular"  7 docs   Nearest: compliance (0.68)
    [ Map to: compliance ▼ ]  [ New canonical: "treasury_circular" ] [ Skip ]

[ Apply Decisions ]
```

Admin approves. System:
1. Writes admin decision to `taxonomy_mappings` (resolved_by="admin", confidence=1.0)
2. If "new canonical" chosen: adds to `taxonomy_canonicals`, computes embedding
3. Retroactively patches the 8/7 `__unclassified` chunks via `get_vector_engine()` — backend-agnostic, works on pgvector, Chroma, and Qdrant
4. Removes from `taxonomy_pending`

**View 3 — Audit Log (transparency)**
```
Recent auto-resolutions (last 7 days)

  "master service agreement"  → contract     similarity 0.91   47 docs
  "non disclosure agreement"  → contract     historical        23 docs
  "compensation policy"       → hr_policy    llm_arbitration   12 docs
  "board resolution"          → compliance   admin             8 docs
```

Admin can see exactly how every label was resolved and override any mapping.

---

### 12.7 Consistency — How Labels Stay Stable Over Time

**Problem:** The LLM is non-deterministic. The same document re-ingested 6 months later might
produce a different raw label. Without a consistency mechanism, taxonomy drifts silently.

**Three mechanisms that prevent drift:**

**Mechanism 1 — Historical mappings table as a deterministic cache**

Once `"master service agreement"` resolves to `"contract"`, that mapping is stored forever.
The next time any document produces `"master service agreement"` — Tier 1 returns `"contract"`
in a single DB lookup. The LLM is not called again for that raw value. Ever.
The mapping table becomes more complete over time → resolution becomes faster and cheaper.

**Mechanism 2 — Embedding similarity, not string matching**

String matching fails: `"contract" ≠ "vendor contract"`.
Embedding similarity succeeds: `sim("vendor contract", "contract") = 0.94 > 0.85`.
All synonyms, paraphrases, and language variants collapse to the same canonical.
The LLM can use any wording — the embedding always maps it to the same canonical.

**Mechanism 3 — Consistency audit (post-batch, async)**

**File:** `src/local_rag/agent/taxonomy_audit.py`

Runs after every ingest batch completes. Checks: did any document get a different canonical
than it received in a previous ingest?

```python
# Pseudo-logic of the audit
for each document ingested in this batch:
    previous_canonical = get_vector_engine().query_metadata(source=doc.source, field="content_category")
    # get_vector_engine() resolves to pgvector, Chroma, or Qdrant based on ACTIVE_VECTOR_BACKEND
    new_canonical = doc.content_category
    if previous_canonical and previous_canonical != new_canonical:
        # Drift detected — the first human-confirmed classification is source of truth
        log_drift_event(doc, previous_canonical, new_canonical)
        if previous_canonical was admin-confirmed:
            override new_canonical with previous_canonical
            increment taxonomy_mappings.hit_count for the correct mapping
```

The first time a human admin confirms a label for a document type, that becomes the
source of truth. All future re-ingests of the same document type auto-correct to match it.

---

### 12.8 Taxonomy Grows With the Corpus — Not With the Codebase

The key property: **the approved list is never defined upfront**. It grows from the corpus.

```
Week 1:  5 approved canonicals,  40% auto-resolved (mappings table nearly empty)
Week 4:  8 approved canonicals,  70% auto-resolved (mappings table has 200 entries)
Week 8: 11 approved canonicals,  90% auto-resolved (mappings table has 500 entries)
Week 12: 13 approved canonicals, 98% auto-resolved (taxonomy essentially stable)
         → admin digest has 2-3 genuinely new document types per week
         → admin spends ~2 minutes per week on taxonomy
```

After 3 months, a mature deployment needs almost no human input. New document types still
surface to the admin, but known types resolve completely autonomously.

---

### 12.9 New Files to Create

| File | Purpose |
|---|---|
| `src/local_rag/agent/taxonomy_resolver.py` | 5-tier resolution engine — called from `extract_document_tags_century()` |
| `src/local_rag/agent/taxonomy_index.py` | Canonical embedding index — build/query/update |
| `src/local_rag/agent/taxonomy_audit.py` | Post-batch drift detection and auto-correction |

### 12.10 Files to Modify

| File | Change |
|---|---|
| `src/local_rag/ingest/doc_enricher.py` | `extract_document_tags_century()` calls `TaxonomyResolver.resolve()` instead of direct parser |
| All ingest call sites that invoke `enrich_chunk_payloads()` | Pass `manifest` — applies to every backend path (Chroma, pgvector, Qdrant). Run `grep -rn "enrich_chunk_payloads" src/local_rag/ingest/` to find all call sites — **every match must pass `manifest=manifest`** |
| `src/local_rag/ingest/corpus_tags.py` | `resolve_allowed_corpus_tag_keys()` reads from `taxonomy_canonicals` DB table instead of manifest YAML |
| `api/routes/builder.py` | Add taxonomy management endpoints (see 12.11) |

### 12.11 New API Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/builder/platform/taxonomy` | List all canonicals + pending for this project |
| `PUT` | `/api/builder/platform/taxonomy/canonical` | Add or rename a canonical (admin) |
| `DELETE` | `/api/builder/platform/taxonomy/canonical/{value}` | Remove a canonical |
| `POST` | `/api/builder/platform/taxonomy/resolve` | Admin resolves pending items (approve/map/skip) |
| `GET` | `/api/builder/platform/taxonomy/audit` | View recent auto-resolution log |

### 12.12 Configuration Fields Added by This Section

| Field | Location | Default | Purpose |
|---|---|---|---|
| `taxonomy.similarity_threshold` | Project config DB | `0.85` | Auto-map above this score |
| `taxonomy.arbitration_threshold` | Project config DB | `0.65` | LLM arbitration below similarity_threshold, above this |
| `taxonomy.pending_threshold` | Project config DB | `5` | Min document count before surfacing pending to admin |
| `taxonomy.open_mode` | Project config DB | `true` (until first canonical defined) | Accept any safe string when no canonicals defined yet |

### 12.13 Updated Implementation Sequence

Add to Phase 3 (Ingest Enrichment Layer):

```
Phase 3B — Taxonomy Management Layer
  15. Create DB tables: taxonomy_canonicals, taxonomy_mappings, taxonomy_pending
  16. Create src/local_rag/agent/taxonomy_index.py       — canonical embedding index
  17. Create src/local_rag/agent/taxonomy_resolver.py    — 5-tier resolution engine
  18. Create src/local_rag/agent/taxonomy_audit.py       — post-batch drift detection
  19. Modify ingest/doc_enricher.py                      — route through TaxonomyResolver
  20. Pass manifest to enrich_chunk_payloads() at ALL ingest call sites [4K]
      — run: grep -rn "enrich_chunk_payloads" src/local_rag/ingest/
      — every match must be updated regardless of backend
  21. Modify ingest/corpus_tags.py                       — read canonicals from DB not YAML
  22. Add taxonomy API endpoints to api/routes/builder.py
  → Verify: ingest 50 docs with no taxonomy defined → all get raw open-mode labels
  → Add 3 canonicals via API → re-ingest 10 docs → labels resolve to canonicals
  → Ingest doc with unknown type → appears in pending after 5 docs
  → Admin resolves via API → retroactive patch applies via get_vector_engine() (backend-agnostic)

Phase 4B — Taxonomy Canvas UI
  23. Add Taxonomy Management panel to canvas settings
      — View 1: approved canonicals list with doc counts (add/remove)
      — View 2: pending review queue with approve/map/skip actions
      — View 3: audit log of recent auto-resolutions
  → Verify: adding canonical in canvas → immediately available in next ingest
  → Verify: resolving pending item → chunks retroactively tagged via active backend (pgvector by default)
```

### 12.14 Key Design Decisions Added by This Section

| Decision | Choice | Reason |
|---|---|---|
| **Taxonomy source of truth** | `taxonomy_canonicals` DB table, not YAML manifest | Org admins cannot edit YAML; DB is admin-editable via canvas UI with no deployment |
| **LLM role** | Signal generator only — never taxonomy authority | LLM output is non-deterministic; deterministic resolution layer sits above it |
| **Resolution order** | Historical cache → embedding similarity → LLM arbitration → stage | Gets faster over time; LLM only called for genuinely ambiguous cases |
| **Arbitration prompt** | Closed — LLM must choose from canonical list, cannot invent | Prevents taxonomy drift through the arbitration path |
| **Pending threshold** | 5 documents before surfacing to admin | Singletons are noise; patterns need N≥5 documents to be actionable |
| **Unclassified documents** | Fully indexed as `__unclassified`, never blocked | Ingest never fails because of taxonomy; retrieval by content still works |
| **Consistency mechanism** | Embedding similarity collapses synonyms; historical cache locks past decisions; audit corrects re-ingest drift | Three independent mechanisms — any one of them catches drift the others miss |
| **Open mode** | Accept any safe string until first canonical is defined | New projects have no taxonomy yet; forcing categories on day 1 produces garbage |
| **Excel handling** | Same enrichment path as PDF — MarkItDown preview → LLM → TaxonomyResolver | Excel produces per-row chunks but document-level taxonomy tag is one LLM call on a file preview, same as prose |
| **Backend agnosticism** | All taxonomy operations — enrichment, retroactive patch, drift audit — go through `get_vector_engine()` from `src/local_rag/index/vector_engine.py` | Active backend is pgvector by default; system works identically on Chroma and Qdrant. No taxonomy code is backend-specific |
| **Retroactive patch mechanism** | `get_vector_engine().upsert()` with updated metadata on affected chunk IDs | Same `VectorEngine` protocol method works on pgvector (JSONB update), Chroma (metadata update), Qdrant (payload update) |
| **enrich_chunk_payloads call sites** | All call sites must pass `manifest=manifest` — verified with `grep -rn "enrich_chunk_payloads" src/local_rag/ingest/` | Enrichment runs before backend divergence — the fix applies once per call site, not once per backend |