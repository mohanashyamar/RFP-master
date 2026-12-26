"""
core/llm.py
-----------
Thin LLM client for answer generation from retrieved context.
Supports OpenAI-compatible providers (OpenAI, Groq, Gemini, Ollama)
and Anthropic's native Messages API.
"""

from __future__ import annotations

import contextvars
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import AsyncIterator, Iterator
import json

import httpx

from local_rag.logger import log
from local_rag.runtime_config.access import active_rag_config


@dataclass(frozen=True)
class LlmCallOverrides:
    provider: str = ""
    api_key: str = ""
    model: str = ""
    base_url: str = ""


_llm_overrides: contextvars.ContextVar[LlmCallOverrides | None] = contextvars.ContextVar(
    "llm_overrides",
    default=None,
)


@contextmanager
def llm_generation_context(
    *,
    provider: str = "",
    api_key: str = "",
    model: str = "",
    base_url: str = "",
) -> Iterator[None]:
    """Thread/async-safe LLM credential overrides for generation (no ``os.environ`` mutation)."""
    token = _llm_overrides.set(
        LlmCallOverrides(
            provider=provider.strip().lower(),
            api_key=api_key.strip(),
            model=model.strip(),
            base_url=base_url.strip(),
        )
    )
    try:
        yield
    finally:
        _llm_overrides.reset(token)


def _baseline_llm_connection() -> tuple[str, str, str, str]:
    models = active_rag_config().models
    overrides = _llm_overrides.get()
    provider = (overrides.provider if overrides else "") or os.getenv("LLM_PROVIDER", models.llm_provider or "")
    api_key = (overrides.api_key if overrides else "") or os.getenv("LLM_API_KEY", models.llm_api_key or "")
    model = (overrides.model if overrides else "") or os.getenv("LLM_MODEL", models.llm_model or "")
    base_url = (overrides.base_url if overrides else "") or os.getenv("LLM_BASE_URL", models.llm_base_url or "")
    return provider, api_key, model, base_url


def _apply_org_bound_catalog_row(
    row: object,
    *,
    provider: str,
    api_key: str,
    base_url: str,
) -> tuple[str, str, str, str]:
    from local_rag.db.model_catalog_store import decrypt_catalog_api_key

    resolved_provider = row.provider_tag.lower().strip() if row.provider_tag else provider
    resolved_model = row.repo_id
    resolved_base_url = row.base_url.strip() if row.base_url else base_url
    resolved_api_key = decrypt_catalog_api_key(row) if row.api_key_enc else api_key
    return resolved_provider, resolved_api_key, resolved_model, resolved_base_url


def _apply_global_catalog_row(
    row: object,
    *,
    provider: str,
    api_key: str,
    base_url: str,
) -> tuple[str, str, str, str]:
    from local_rag.db.model_catalog_store import decrypt_catalog_api_key

    resolved_provider = (row.provider_tag or provider or "openai").lower().strip()
    resolved_model = row.repo_id
    resolved_base_url = row.base_url.strip() if row.base_url and not base_url.strip() else base_url
    resolved_api_key = (
        decrypt_catalog_api_key(row) if row.api_key_enc and not api_key.strip() else api_key
    )
    return resolved_provider, resolved_api_key, resolved_model, resolved_base_url


def _normalize_llm_connection(
    provider: str,
    api_key: str,
    model: str,
    base_url: str,
) -> tuple[str, str, str, str]:
    return (
        str(provider).lower().strip(),
        str(api_key).strip(),
        str(model).strip(),
        str(base_url).strip(),
    )


def _resolve_llm_connection() -> tuple[str, str, str, str]:
    provider, api_key, model, base_url = _baseline_llm_connection()
    if not model.strip():
        return _normalize_llm_connection(provider, api_key, model, base_url)
    from local_rag.db.model_catalog_resolve import resolve_llm_catalog_row
    from local_rag.generation.runtime import get_generation_org_id

    row = resolve_llm_catalog_row(model, org_id=get_generation_org_id())
    if row is not None:
        if bool((row.org_id or "").strip()):
            provider, api_key, model, base_url = _apply_org_bound_catalog_row(
                row, provider=provider, api_key=api_key, base_url=base_url,
            )
        else:
            provider, api_key, model, base_url = _apply_global_catalog_row(
                row, provider=provider, api_key=api_key, base_url=base_url,
            )
    return _normalize_llm_connection(provider, api_key, model, base_url)

def default_system_prompt() -> str:
    """Legacy helper; prefer GenerationPipeline + template registry."""
    from local_rag.prompt.defaults import platform_default_answer_system

    return platform_default_answer_system()


_SYSTEM_PROMPT = default_system_prompt()

CONTENT_TYPE_JSON = "application/json"
OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"
ERR_LLM_NOT_CONFIGURED = "LLM not configured. Set LLM_PROVIDER and LLM_MODEL in Settings."
ERR_ANTHROPIC_API_KEY_REQUIRED = "LLM_API_KEY is required for Anthropic."


def _effective_max_output_tokens() -> int:
    raw = int(active_rag_config().models.llm_max_output_tokens or 8192)
    return max(256, min(raw, 200_000))

def _openai_compatible_base_url(base_url: str) -> str:
    effective_base = base_url.strip() or OPENAI_DEFAULT_BASE_URL
    effective_base = effective_base.rstrip("/")
    if not effective_base.endswith("/v1"):
        effective_base += "/v1"
    return effective_base


_HYDE_PROMPT = (
    "Write a short hypothetical passage (2-4 sentences) that would appear in the "
    "organization's knowledge base answering this question. Use professional, "
    "factual tone. Do not say you are hypothetical."
)


def generate_hyde_passage(question: str) -> str:
    """Single cheap LLM call for HyDE-style query expansion."""
    return generate(
        f"{_HYDE_PROMPT}\n\nQuestion: {question}",
        "<reference_materials><document>HyDE seed.</document></reference_materials>",
    )


def _stream_chat_body(
    model: str,
    max_out: int,
    effective_system: str,
    effective_user: str,
    temperature: float | None,
) -> dict:
    body: dict = {
        "model": model,
        "max_tokens": max_out,
        "stream": True,
        "stream_options": {"include_usage": True},
        "messages": [
            {"role": "system", "content": effective_system},
            {"role": "user", "content": effective_user},
        ],
    }
    if temperature is not None:
        body["temperature"] = temperature
    return body


async def _iter_anthropic_sse_deltas(
    resp: httpx.Response,
    usage_out: dict[str, int | None] | None = None,
) -> AsyncIterator[str]:
    async for line in resp.aiter_lines():
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            event = json.loads(payload)
        except json.JSONDecodeError:
            continue
        etype = event.get("type")
        if usage_out is not None:
            if etype == "message_start":
                msg_usage = (event.get("message") or {}).get("usage")
                if isinstance(msg_usage, dict) and msg_usage.get("input_tokens") is not None:
                    usage_out["input_tokens"] = int(msg_usage["input_tokens"])
            elif etype == "message_delta":
                delta_usage = event.get("usage")
                if isinstance(delta_usage, dict) and delta_usage.get("output_tokens") is not None:
                    usage_out["output_tokens"] = int(delta_usage["output_tokens"])
        if etype == "content_block_delta":
            delta = event.get("delta") or {}
            if delta.get("type") == "text_delta" and delta.get("text"):
                yield str(delta["text"])


async def _iter_openai_sse_deltas(
    resp: httpx.Response,
    usage_out: dict[str, int | None] | None = None,
) -> AsyncIterator[str]:
    async for line in resp.aiter_lines():
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload:
            continue
        if payload == "[DONE]":
            break
        try:
            chunk = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if usage_out is not None and isinstance(chunk.get("usage"), dict):
            u = chunk["usage"]
            if u.get("prompt_tokens") is not None:
                usage_out["input_tokens"] = int(u["prompt_tokens"])
            if u.get("completion_tokens") is not None:
                usage_out["output_tokens"] = int(u["completion_tokens"])
        choices = chunk.get("choices") or []
        if not choices:
            continue
        delta = (choices[0].get("delta") or {}).get("content")
        if delta:
            yield str(delta)


async def generate_stream_async(
    question: str,
    context: str,
    *,
    system: str | None = None,
    user_message: str | None = None,
    max_tokens: int | None = None,
    temperature: float | None = None,
) -> AsyncIterator[str]:
    """Stream LLM answer tokens (OpenAI-compatible SSE; Anthropic yields one block)."""
    provider, api_key, model, base_url = _resolve_llm_connection()
    if not provider or not model:
        raise ValueError(ERR_LLM_NOT_CONFIGURED)
    effective_user = user_message if user_message is not None else f"{context}\n\nQuestion: {question}"
    effective_system = system if system is not None else _SYSTEM_PROMPT
    max_out = max_tokens if max_tokens is not None else _effective_max_output_tokens()
    max_out = max(64, min(max_out, 200_000))
    if provider == "anthropic":
        if not api_key:
            raise ValueError(ERR_ANTHROPIC_API_KEY_REQUIRED)
        anth_body: dict = {
            "model": model,
            "max_tokens": max_out,
            "system": effective_system,
            "messages": [{"role": "user", "content": effective_user}],
            "stream": True,
        }
        if temperature is not None:
            anth_body["temperature"] = temperature
        anth_headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": CONTENT_TYPE_JSON,
        }
        usage_out: dict[str, int | None] = {"input_tokens": None, "output_tokens": None}
        streamed_chunks: list[str] = []
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream(
                    "POST",
                    "https://api.anthropic.com/v1/messages",
                    headers=anth_headers,
                    json=anth_body,
                ) as resp:
                    resp.raise_for_status()
                    async for delta in _iter_anthropic_sse_deltas(resp, usage_out=usage_out):
                        streamed_chunks.append(delta)
                        yield delta
        finally:
            _record_stream_usage(effective_user, "".join(streamed_chunks), usage_out)
        return
    effective_base = _openai_compatible_base_url(base_url)
    headers: dict[str, str] = {"Content-Type": CONTENT_TYPE_JSON}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = _stream_chat_body(model, max_out, effective_system, effective_user, temperature)
    usage_out = {"input_tokens": None, "output_tokens": None}
    streamed_chunks = []
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST",
                f"{effective_base}/chat/completions",
                headers=headers,
                json=body,
            ) as resp:
                resp.raise_for_status()
                async for delta in _iter_openai_sse_deltas(resp, usage_out=usage_out):
                    streamed_chunks.append(delta)
                    yield delta
    finally:
        _record_stream_usage(effective_user, "".join(streamed_chunks), usage_out)


def _record_stream_usage(
    input_text: str,
    output_text: str,
    usage_out: dict[str, int | None],
) -> None:
    if not output_text and usage_out.get("input_tokens") is None and usage_out.get("output_tokens") is None:
        return
    try:
        from local_rag.telemetry.usage import get_usage_accumulator

        accumulator = get_usage_accumulator(create=True)
        if accumulator is not None:
            accumulator.record_llm(
                input_text=input_text,
                output_text=output_text,
                input_tokens=usage_out.get("input_tokens"),
                output_tokens=usage_out.get("output_tokens"),
            )
    except Exception:
        pass


async def generate_async(
    question: str,
    context: str,
    *,
    system: str | None = None,
    user_message: str | None = None,
    max_tokens: int | None = None,
    temperature: float | None = None,
) -> str:
    """Async LLM answer generation."""
    provider, api_key, model, base_url = _resolve_llm_connection()
    if not provider or not model:
        raise ValueError(ERR_LLM_NOT_CONFIGURED)
    effective_user = user_message if user_message is not None else f"{context}\n\nQuestion: {question}"
    effective_system = system if system is not None else _SYSTEM_PROMPT
    max_out = max_tokens if max_tokens is not None else _effective_max_output_tokens()
    max_out = max(64, min(max_out, 200_000))
    if provider == "anthropic":
        if not api_key:
            raise ValueError(ERR_ANTHROPIC_API_KEY_REQUIRED)
        return await _call_anthropic_async(
            api_key, model, effective_user, max_out, system=effective_system, temperature=temperature,
        )
    effective_base = _openai_compatible_base_url(base_url)
    return await _call_openai_compat_async(
        api_key, model, effective_base, effective_user, max_out,
        system=effective_system, temperature=temperature,
    )


def generate(question: str, context: str) -> str:
    """Retrieved context + question → LLM answer string."""
    provider, api_key, model, base_url = _resolve_llm_connection()

    if not provider or not model:
        log.warning("[llm] Not configured — set LLM_PROVIDER and LLM_MODEL in Settings.")
        raise ValueError(ERR_LLM_NOT_CONFIGURED)

    log.info("[llm] provider=%s  model=%s", provider, model)
    user_message = f"{context}\n\nQuestion: {question}"
    t0 = time.perf_counter()
    max_out = _effective_max_output_tokens()

    if provider == "anthropic":
        if not api_key:
            raise ValueError(ERR_ANTHROPIC_API_KEY_REQUIRED)
        result = _call_anthropic(api_key, model, user_message, max_out)
    else:
        effective_base = _openai_compatible_base_url(base_url)
        result = _call_openai_compat(api_key, model, effective_base, user_message, max_out)

    log.info("[llm] answer ready  %.2fs  %d chars", time.perf_counter() - t0, len(result))
    return result


def complete_task(*, system: str, user: str, max_tokens: int = 512) -> str:
    """Short LLM completion with a custom system prompt (ingest enrichment, tools)."""
    models = active_rag_config().models
    provider = os.getenv("LLM_PROVIDER", models.llm_provider or "").lower().strip()
    api_key = os.getenv("LLM_API_KEY", models.llm_api_key or "").strip()
    model = os.getenv("LLM_MODEL", models.llm_model or "").strip()
    base_url = os.getenv("LLM_BASE_URL", models.llm_base_url or "").strip()
    if not provider or not model:
        raise ValueError(ERR_LLM_NOT_CONFIGURED)
    cap = max(64, min(max_tokens, 4096))
    if provider == "anthropic":
        if not api_key:
            raise ValueError(ERR_ANTHROPIC_API_KEY_REQUIRED)
        return _call_anthropic(api_key, model, user, cap, system=system)
    effective_base = _openai_compatible_base_url(base_url)
    return _call_openai_compat(api_key, model, effective_base, user, cap, system=system)


def _call_anthropic(
    api_key: str,
    model: str,
    user_message: str,
    max_tokens: int,
    *,
    system: str = _SYSTEM_PROMPT,
) -> str:
    try:
        from local_rag.http_retry import post_with_retry_sync

        resp = post_with_retry_sync(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key":          api_key,
                "anthropic-version":  "2023-06-01",
                "content-type": CONTENT_TYPE_JSON,
            },
            json={
                "model":      model,
                "max_tokens": max_tokens,
                "system":     system,
                "messages":   [{"role": "user", "content": user_message}],
            },
            timeout=120.0,
            client_cls=httpx.Client,
        )
        payload = resp.json()
        from local_rag.telemetry.usage import get_usage_accumulator

        content = payload["content"][0]["text"]
        usage_block = payload.get("usage") if isinstance(payload, dict) else None
        input_tokens = usage_block.get("input_tokens") if isinstance(usage_block, dict) else None
        output_tokens = usage_block.get("output_tokens") if isinstance(usage_block, dict) else None
        accumulator = get_usage_accumulator(create=True)
        if accumulator is not None:
            accumulator.record_llm(
                input_text=user_message,
                output_text=content,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        return content
    except httpx.TimeoutException:
        log.error("[llm] Anthropic request timed out (120 s)")
        raise
    except httpx.HTTPStatusError as exc:
        log.error(
            f"[llm] Anthropic HTTP {exc.response.status_code}: "
            f"{exc.response.text[:200]}"
        )
        raise


async def _call_anthropic_async(
    api_key: str,
    model: str,
    user_message: str,
    max_tokens: int,
    *,
    system: str = _SYSTEM_PROMPT,
    temperature: float | None = None,
) -> str:
    payload: dict = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": user_message}],
    }
    if temperature is not None:
        payload["temperature"] = temperature
    from local_rag.http_retry import post_with_retry_async

    resp = await post_with_retry_async(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": CONTENT_TYPE_JSON,
        },
        json=payload,
        timeout=120.0,
        client_cls=httpx.AsyncClient,
    )
    payload = resp.json()
    from local_rag.telemetry.usage import get_usage_accumulator

    content = payload["content"][0]["text"]
    usage_block = payload.get("usage") if isinstance(payload, dict) else None
    input_tokens = usage_block.get("input_tokens") if isinstance(usage_block, dict) else None
    output_tokens = usage_block.get("output_tokens") if isinstance(usage_block, dict) else None
    accumulator = get_usage_accumulator(create=True)
    if accumulator is not None:
        accumulator.record_llm(
            input_text=user_message,
            output_text=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
    return content


async def _call_openai_compat_async(
    api_key: str,
    model: str,
    base_url: str,
    user_message: str,
    max_tokens: int,
    *,
    system: str = _SYSTEM_PROMPT,
    temperature: float | None = None,
) -> str:
    headers: dict[str, str] = {"Content-Type": CONTENT_TYPE_JSON}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body: dict = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_message},
        ],
    }
    if temperature is not None:
        body["temperature"] = temperature
    from local_rag.http_retry import post_with_retry_async

    resp = await post_with_retry_async(
        f"{base_url}/chat/completions",
        headers=headers,
        json=body,
        timeout=120.0,
        client_cls=httpx.AsyncClient,
    )
    payload = resp.json()
    from local_rag.telemetry.usage import get_usage_accumulator

    usage_block = payload.get("usage") if isinstance(payload, dict) else None
    input_tokens = usage_block.get("prompt_tokens") if isinstance(usage_block, dict) else None
    output_tokens = usage_block.get("completion_tokens") if isinstance(usage_block, dict) else None
    content = payload["choices"][0]["message"]["content"]
    accumulator = get_usage_accumulator(create=True)
    if accumulator is not None:
        accumulator.record_llm(
            input_text=user_message,
            output_text=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
    return content


def _call_openai_compat(
    api_key: str,
    model: str,
    base_url: str,
    user_message: str,
    max_tokens: int,
    *,
    system: str = _SYSTEM_PROMPT,
) -> str:
    headers: dict[str, str] = {"Content-Type": CONTENT_TYPE_JSON}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        from local_rag.http_retry import post_with_retry_sync

        resp = post_with_retry_sync(
            f"{base_url}/chat/completions",
            headers=headers,
            json={
                "model":      model,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user",   "content": user_message},
                ],
            },
            timeout=120.0,
            client_cls=httpx.Client,
        )
        payload = resp.json()
        from local_rag.telemetry.usage import get_usage_accumulator

        usage_block = payload.get("usage") if isinstance(payload, dict) else None
        input_tokens = usage_block.get("prompt_tokens") if isinstance(usage_block, dict) else None
        output_tokens = usage_block.get("completion_tokens") if isinstance(usage_block, dict) else None
        content = payload["choices"][0]["message"]["content"]
        accumulator = get_usage_accumulator(create=True)
        if accumulator is not None:
            accumulator.record_llm(
                input_text=user_message,
                output_text=content,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        return content
    except httpx.TimeoutException:
        log.error("[llm] Request to %s timed out (120 s)", base_url)
        raise
    except httpx.HTTPStatusError as exc:
        log.error(
            f"[llm] HTTP {exc.response.status_code} from {base_url}: "
            f"{exc.response.text[:200]}"
        )
        raise
