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


def _resolve_llm_connection() -> tuple[str, str, str, str]:
    models = active_rag_config().models
    overrides = _llm_overrides.get()
    if overrides is not None:
        provider = overrides.provider or os.getenv("LLM_PROVIDER", models.llm_provider or "")
        api_key = overrides.api_key or os.getenv("LLM_API_KEY", models.llm_api_key or "")
        model = overrides.model or os.getenv("LLM_MODEL", models.llm_model or "")
        base_url = overrides.base_url or os.getenv("LLM_BASE_URL", models.llm_base_url or "")
    else:
        provider = os.getenv("LLM_PROVIDER", models.llm_provider or "")
        api_key = os.getenv("LLM_API_KEY", models.llm_api_key or "")
        model = os.getenv("LLM_MODEL", models.llm_model or "")
        base_url = os.getenv("LLM_BASE_URL", models.llm_base_url or "")
    return (
        str(provider).lower().strip(),
        str(api_key).strip(),
        str(model).strip(),
        str(base_url).strip(),
    )

def default_system_prompt() -> str:
    """Legacy helper; prefer GenerationPipeline + template registry."""
    return (
        "You are a helpful assistant. Use ONLY the provided reference materials. "
        "Do not invent facts. If materials are insufficient, say so briefly."
    )


_SYSTEM_PROMPT = default_system_prompt()

CONTENT_TYPE_JSON = "application/json"
OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"
ERR_LLM_NOT_CONFIGURED = "LLM not configured. Set LLM_PROVIDER and LLM_MODEL in Settings."
ERR_ANTHROPIC_API_KEY_REQUIRED = "LLM_API_KEY is required for Anthropic."


def _effective_max_output_tokens() -> int:
    raw = int(active_rag_config().models.llm_max_output_tokens or 8192)
    return max(256, min(raw, 200_000))

_PROVIDER_BASE_URLS: dict[str, str] = {
    "openai": OPENAI_DEFAULT_BASE_URL,
    "groq":    "https://api.groq.com/openai/v1",
    "gemini":  "https://generativelanguage.googleapis.com/v1beta/openai/v1",
    "ollama":  "http://localhost:11434/v1",
}


_HYDE_PROMPT = (
    "Write a short hypothetical passage (2-4 sentences) that would appear in an RFP "
    "response document answering this question. Use professional vendor tone. "
    "Do not say you are hypothetical."
)


def generate_hyde_passage(question: str) -> str:
    """Single cheap LLM call for HyDE-style query expansion."""
    return generate(
        f"{_HYDE_PROMPT}\n\nQuestion: {question}",
        "<reference_materials><document>HyDE seed.</document></reference_materials>",
    )


def _openai_compatible_base_url(provider: str, base_url: str) -> str:
    effective_base = base_url or _PROVIDER_BASE_URLS.get(provider, OPENAI_DEFAULT_BASE_URL)
    effective_base = effective_base.rstrip("/")
    if not effective_base.endswith("/v1"):
        effective_base += "/v1"
    return effective_base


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
        "messages": [
            {"role": "system", "content": effective_system},
            {"role": "user", "content": effective_user},
        ],
    }
    if temperature is not None:
        body["temperature"] = temperature
    return body


async def _iter_openai_sse_deltas(resp: httpx.Response) -> AsyncIterator[str]:
    async for line in resp.aiter_lines():
        if not line.startswith("data:"):
            continue
        payload = line[6:].strip()
        if payload == "[DONE]":
            break
        try:
            chunk = json.loads(payload)
        except json.JSONDecodeError:
            continue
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
        text = await _call_anthropic_async(
            api_key, model, effective_user, max_out,
            system=effective_system, temperature=temperature,
        )
        if text:
            yield text
        return
    effective_base = _openai_compatible_base_url(provider, base_url)
    headers: dict[str, str] = {"Content-Type": CONTENT_TYPE_JSON}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = _stream_chat_body(model, max_out, effective_system, effective_user, temperature)
    async with httpx.AsyncClient(timeout=120.0) as client:
        async with client.stream(
            "POST",
            f"{effective_base}/chat/completions",
            headers=headers,
            json=body,
        ) as resp:
            resp.raise_for_status()
            async for delta in _iter_openai_sse_deltas(resp):
                yield delta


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
    effective_base = base_url or _PROVIDER_BASE_URLS.get(provider, OPENAI_DEFAULT_BASE_URL)
    effective_base = effective_base.rstrip("/")
    if not effective_base.endswith("/v1"):
        effective_base += "/v1"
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

    log.info(f"[llm] provider={provider}  model={model}")
    user_message = f"{context}\n\nQuestion: {question}"
    t0 = time.perf_counter()
    max_out = _effective_max_output_tokens()

    if provider == "anthropic":
        if not api_key:
            raise ValueError(ERR_ANTHROPIC_API_KEY_REQUIRED)
        result = _call_anthropic(api_key, model, user_message, max_out)
    else:
        effective_base = base_url or _PROVIDER_BASE_URLS.get(provider, OPENAI_DEFAULT_BASE_URL)
        effective_base = effective_base.rstrip("/")
        if not effective_base.endswith("/v1"):
            effective_base += "/v1"
        result = _call_openai_compat(api_key, model, effective_base, user_message, max_out)

    log.info(f"[llm] answer ready  {time.perf_counter() - t0:.2f}s  {len(result)} chars")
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
    effective_base = base_url or _PROVIDER_BASE_URLS.get(provider, OPENAI_DEFAULT_BASE_URL)
    effective_base = effective_base.rstrip("/")
    if not effective_base.endswith("/v1"):
        effective_base += "/v1"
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
        resp = httpx.post(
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
        )
        resp.raise_for_status()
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
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": CONTENT_TYPE_JSON,
            },
            json=payload,
        )
        resp.raise_for_status()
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
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json=body,
        )
        resp.raise_for_status()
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
        resp = httpx.post(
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
        )
        resp.raise_for_status()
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
        log.error(f"[llm] Request to {base_url} timed out (120 s)")
        raise
    except httpx.HTTPStatusError as exc:
        log.error(
            f"[llm] HTTP {exc.response.status_code} from {base_url}: "
            f"{exc.response.text[:200]}"
        )
        raise
