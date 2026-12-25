"""True incremental SSE streaming for OpenAI-compatible /v1/chat/completions."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import Request

from api.middleware.usage_metering import schedule_usage_event
from api.services.openai_compat import (
    CallerAuthContext,
    OpenAIChatCompletionRequest,
    OpenAIUsage,
    _build_generate_request,
    estimate_tokens,
    extract_query_and_prompt,
    format_citations,
    format_question_with_history,
    resolve_target_model,
    scoped_openai_caller,
)
from api.services.project_generate import project_generate_event_stream
from local_rag.logger import log


def prepare_openai_stream_context(
    req: OpenAIChatCompletionRequest,
    caller: CallerAuthContext,
    *,
    x_org_id: str | None = None,
) -> dict[str, Any]:
    """Validate model/auth/messages before opening the SSE response stream."""
    project_id, org_id, canonical_model = resolve_target_model(
        req.model,
        caller,
        rag_options=req.rag_options,
        x_org_id=x_org_id,
    )
    _latest_query, prompt_text = extract_query_and_prompt(req.messages)
    question = format_question_with_history(req.messages)
    model_wants_agentic = req.model.strip().lower().endswith("-agentic")
    agentic_enabled = bool(
        req.agentic
        or (req.rag_options is not None and req.rag_options.agentic)
        or model_wants_agentic
    )
    agentic_steps = (
        req.agentic_max_steps
        if req.agentic_max_steps is not None
        else (req.rag_options.agentic_max_steps if req.rag_options is not None else 3)
    )
    gen_req = _build_generate_request(
        question,
        req.rag_options,
        agentic=agentic_enabled,
        agentic_max_steps=agentic_steps,
    )
    include_citations = req.rag_options.include_citations if req.rag_options is not None else True
    return {
        "project_id": project_id,
        "org_id": org_id,
        "canonical_model": canonical_model,
        "gen_req": gen_req,
        "prompt_text": prompt_text,
        "include_citations": include_citations,
    }


async def stream_openai_rag_completion(
    ctx: dict[str, Any],
    caller: CallerAuthContext,
    *,
    request: Request | None = None,
) -> AsyncIterator[str]:
    """Incrementally forward project_generate_event_stream tokens as OpenAI SSE chunks."""
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    created = int(time.time())
    model = ctx["canonical_model"]
    project_id = ctx["project_id"]
    org_id = ctx["org_id"]
    gen_req = ctx["gen_req"]
    prompt_text = ctx["prompt_text"]
    include_citations = ctx["include_citations"]

    base = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
    }
    yield f"data: {json.dumps({**base, 'choices': [{'index': 0, 'delta': {'role': 'assistant'}, 'finish_reason': None}]})}\n\n"

    emitted_tokens: list[str] = []
    done_payload: dict[str, Any] = {}
    with scoped_openai_caller(caller, org_id=org_id):
        try:
            async for raw_frame in project_generate_event_stream(project_id, gen_req, request=request):
                if not raw_frame or raw_frame.startswith(":"):
                    if raw_frame.startswith(":"):
                        yield raw_frame
                    continue
                if not raw_frame.startswith("data: "):
                    continue
                try:
                    event = json.loads(raw_frame[6:].strip())
                except Exception:
                    continue
                etype = event.get("type")
                if etype == "token":
                    text = str(event.get("text") or "")
                    if text:
                        emitted_tokens.append(text)
                        yield f"data: {json.dumps({**base, 'choices': [{'index': 0, 'delta': {'content': text}, 'finish_reason': None}]})}\n\n"
                elif etype == "done":
                    done_payload = event
                elif etype == "error":
                    fallback = "Information not found in knowledge base."
                    if not emitted_tokens:
                        emitted_tokens.append(fallback)
                        yield f"data: {json.dumps({**base, 'choices': [{'index': 0, 'delta': {'content': fallback}, 'finish_reason': None}]})}\n\n"
        except Exception as exc:
            log.warning("[openai-compat] Incremental stream failed project=%s error=%s", project_id, exc)
            if not emitted_tokens:
                fallback = "Information not found in knowledge base."
                emitted_tokens.append(fallback)
                yield f"data: {json.dumps({**base, 'choices': [{'index': 0, 'delta': {'content': fallback}, 'finish_reason': None}]})}\n\n"

    if not emitted_tokens:
        fallback = str(done_payload.get("answer") or "Information not found in knowledge base.")
        emitted_tokens.append(fallback)
        yield f"data: {json.dumps({**base, 'choices': [{'index': 0, 'delta': {'content': fallback}, 'finish_reason': None}]})}\n\n"

    final_answer = "".join(emitted_tokens)
    prompt_tokens = estimate_tokens(prompt_text)
    completion_tokens = estimate_tokens(final_answer)
    usage = OpenAIUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
    )
    raw_results = done_payload.get("results") if isinstance(done_payload.get("results"), list) else []
    citations = format_citations(raw_results) if include_citations else []

    final_frame: dict[str, Any] = {
        **base,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        "usage": usage.model_dump(),
    }
    if include_citations:
        final_frame["citations"] = [c.model_dump() for c in citations]
    if isinstance(done_payload.get("faithfulness"), dict):
        final_frame["faithfulness"] = done_payload["faithfulness"]
    if isinstance(done_payload.get("agentic_trace"), dict):
        final_frame["agentic_trace"] = done_payload["agentic_trace"]

    schedule_usage_event(
        org_id=org_id,
        event_type="openai_chat_completions",
        metadata={
            "project_id": project_id,
            "model": model,
            "stream": True,
            "total_tokens": usage.total_tokens,
        },
    )
    yield f"data: {json.dumps(final_frame)}\n\n"
    yield "data: [DONE]\n\n"
