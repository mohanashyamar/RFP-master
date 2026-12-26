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
    OpenAIUsage,
    estimate_tokens,
    format_citations,
    scoped_openai_caller,
)
from api.services.project_generate import project_generate_event_stream
from local_rag.logger import log


def _openai_stream_error_frame(message: str, *, code: str = "upstream_error") -> str:
    payload = {
        "error": {
            "message": message,
            "type": "server_error",
            "code": code,
        }
    }
    return f"data: {json.dumps(payload)}\n\n"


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
    stream_error: str | None = None
    usage_recorded = False

    def _record_usage(*, disconnected: bool = False) -> OpenAIUsage:
        nonlocal usage_recorded
        final_answer = "".join(emitted_tokens)
        prompt_tokens = estimate_tokens(prompt_text)
        completion_tokens = estimate_tokens(final_answer)
        usage = OpenAIUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        )
        if not usage_recorded:
            usage_recorded = True
            schedule_usage_event(
                org_id=org_id,
                event_type="openai_chat_completions",
                metadata={
                    "project_id": project_id,
                    "model": model,
                    "stream": True,
                    "total_tokens": usage.total_tokens,
                    **({"disconnected": True} if disconnected else {}),
                    **({"error": True} if stream_error else {}),
                },
            )
        return usage

    try:
        with scoped_openai_caller(caller, org_id=org_id):
            inner_stream = project_generate_event_stream(project_id, gen_req, request=request)
            try:
                async for raw_frame in inner_stream:
                    if not raw_frame or raw_frame.startswith(":"):
                        if raw_frame.startswith(":"):
                            yield raw_frame
                        continue
                    if not raw_frame.startswith("data:"):
                        continue
                    try:
                        event = json.loads(raw_frame[5:].strip())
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
                        if event.get("code") in {"kb_not_ready", "kb_empty"}:
                            break
                        stream_error = str(
                            event.get("error") or event.get("detail") or "Upstream generation error."
                        )
                        yield _openai_stream_error_frame(stream_error)
                        yield "data: [DONE]\n\n"
                        return
            except Exception as exc:
                log.warning("[openai-compat] Incremental stream failed project=%s error=%s", project_id, exc)
                stream_error = "Upstream generation failed."
                yield _openai_stream_error_frame(stream_error)
                yield "data: [DONE]\n\n"
                return
            finally:
                await inner_stream.aclose()

        if not emitted_tokens:
            fallback = str(done_payload.get("answer") or "Information not found in knowledge base.")
            emitted_tokens.append(fallback)
            yield f"data: {json.dumps({**base, 'choices': [{'index': 0, 'delta': {'content': fallback}, 'finish_reason': None}]})}\n\n"

        usage = _record_usage()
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

        yield f"data: {json.dumps(final_frame)}\n\n"
        yield "data: [DONE]\n\n"
    finally:
        if not usage_recorded:
            _record_usage(disconnected=True)
