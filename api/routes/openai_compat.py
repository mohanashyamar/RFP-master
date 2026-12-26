"""OpenAI-compatible /v1/models, /v1/chat/completions, and /widget/rag-widget.js routes."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from api.middleware.usage_metering import schedule_usage_event
from api.services.openai_compat import (
    CallerAuthContext,
    OpenAIChatCompletionRequest,
    OpenAICompatError,
    OpenAIModelListResponse,
    authenticate_openai_caller,
    build_chat_completion_response,
    execute_openai_rag_completion,
    list_authorized_models,
    openai_error_response,
    prepare_openai_completion_context,
    resolve_target_model,
    resolve_verified_org_id,
    stream_chat_completion_events,
)
from local_rag.logger import log
from local_rag.security.rate_limit.policy import RateLimitPolicyKind, rate_limit_enabled
from local_rag.security.rate_limit.service import check_rate_limit_async

router = APIRouter(tags=["openai-compat"])

_WIDGET_BUNDLE_PATH = (
    Path(__file__).resolve().parent.parent.parent / "ui" / "public" / "rag-widget.js"
)


async def _enforce_openai_rate_limit(
    caller: CallerAuthContext,
    *,
    org_id: str | None = None,
) -> JSONResponse | None:
    if not rate_limit_enabled():
        return None
    bucket = hashlib.sha256(caller.rate_limit_identity.encode("utf-8")).hexdigest()[:24]
    result = await check_rate_limit_async(
        kind=RateLimitPolicyKind.GENERAL,
        bucket_key=bucket,
        org_id=org_id,
    )
    if result.unavailable:
        return openai_error_response(
            503,
            "Rate limit service temporarily unavailable.",
            error_type="server_error",
            code="rate_limit_unavailable",
        )
    if result.limited:
        return openai_error_response(
            429,
            "Rate limit exceeded. Please retry later.",
            error_type="rate_limit_error",
            code="rate_limit_exceeded",
        )
    return None


@router.get("/v1/models", response_model=OpenAIModelListResponse)
async def list_openai_models(
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> Any:
    """List authorized RAG projects as OpenAI-compatible model objects."""
    try:
        caller = authenticate_openai_caller(
            authorization=authorization,
            x_api_key=x_api_key,
        )
        verified_org_id = resolve_verified_org_id(caller, x_org_id=x_org_id)
        rate_block = await _enforce_openai_rate_limit(caller, org_id=verified_org_id)
        if rate_block is not None:
            return rate_block
        models = list_authorized_models(caller, x_org_id=x_org_id)
        return OpenAIModelListResponse(data=models)
    except OpenAICompatError as exc:
        return exc.to_response()


@router.post("/v1/chat/completions")
async def create_openai_chat_completion(
    req: OpenAIChatCompletionRequest,
    request: Request,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> Response:
    """OpenAI-compatible Chat Completions endpoint backed by Nexus RAG Platform retrieval."""
    try:
        caller = authenticate_openai_caller(
            authorization=authorization,
            x_api_key=x_api_key,
        )
        _project_id, resolved_org_id, _model_id = resolve_target_model(
            req.model,
            caller,
            rag_options=req.rag_options,
            x_org_id=x_org_id,
        )
        rate_block = await _enforce_openai_rate_limit(caller, org_id=resolved_org_id)
        if rate_block is not None:
            return rate_block
        if req.stream:
            from api.services.openai_compat_stream import stream_openai_rag_completion

            stream_ctx = prepare_openai_completion_context(req, caller, x_org_id=x_org_id)
            return StreamingResponse(
                stream_openai_rag_completion(stream_ctx, caller, request=request),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "X-Accel-Buffering": "no",
                },
            )
        result = await execute_openai_rag_completion(req, caller, x_org_id=x_org_id)
    except OpenAICompatError as exc:
        return exc.to_response()
    except Exception as exc:
        log.warning(
            "[openai-compat] Completion failed path=%s error=%s",
            request.url.path,
            exc,
        )
        return openai_error_response(
            500,
            "Internal error while generating RAG completion.",
            error_type="server_error",
            code="internal_error",
        )

    schedule_usage_event(
        org_id=result.org_id,
        event_type="openai_chat_completions",
        metadata={
            "project_id": result.project_id,
            "model": result.model,
            "stream": req.stream,
            "total_tokens": result.usage.total_tokens,
        },
    )

    if req.stream:
        return StreamingResponse(
            stream_chat_completion_events(result),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )
    return JSONResponse(status_code=200, content=build_chat_completion_response(result))


@router.get("/widget/rag-widget.js")
async def get_embeddable_widget_script() -> Response:
    """Serve the zero-dependency Shadow-DOM embeddable chat widget script."""
    if not _WIDGET_BUNDLE_PATH.is_file():
        return openai_error_response(
            404,
            "Embeddable widget bundle not found.",
            error_type="invalid_request_error",
            code="widget_not_found",
        )
    script_text = _WIDGET_BUNDLE_PATH.read_text(encoding="utf-8")
    return Response(
        content=script_text,
        media_type="application/javascript; charset=utf-8",
        headers={
            "Cache-Control": "public, max-age=300",
            "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "cross-origin",
        },
    )
