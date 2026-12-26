"""OpenAI-compatible /v1/models and /v1/chat/completions service layer."""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from api.routes.generate import GenerateRequest
from api.services.openai_compat_schemas import (
    OpenAIChatCompletionRequest,
    OpenAIChatMessage,
    OpenAICitation,
    OpenAICompatError,
    OpenAIErrorDetail,
    OpenAIErrorEnvelope,
    OpenAIModelListResponse,
    OpenAIModelObject,
    OpenAIRagOptions,
    OpenAIUsage,
    openai_error_response,
)
from api.services.project_generate import run_project_generate
from local_rag.logger import log
from local_rag.org.context import reset_active_org_id, set_active_org_id
from local_rag.project.loader import load_manifest
from local_rag.security.api_key_registry import (
    authenticate_api_key,
    bind_request_api_key_org_roles,
    bind_request_api_key_scope,
)
from local_rag.security.jwt_auth import (
    AccessTokenClaims,
    decode_access_token,
    is_jwt_configured,
    resolve_bearer_token,
)
from local_rag.security.jwt_denylist import is_access_token_jti_denied
from local_rag.security.request_principal import (
    RequestPrincipal,
    bind_request_principal,
    principal_from_org_roles,
    reset_request_principal,
)
from local_rag.security.user_scope_cache import load_user_scope_snapshot
from local_rag.security.user_store import get_user_by_id
from local_rag.telemetry.usage import (
    UsageAccumulator,
    bind_usage_accumulator,
    reset_usage_accumulator,
)
from local_rag.workspace.access import AccessDeniedError, assert_project_read_access
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.org import list_organizations, project_ids_for_org

__all__ = [
    "CallerAuthContext",
    "OpenAIChatCompletionRequest",
    "OpenAIChatMessage",
    "OpenAICitation",
    "OpenAICompatError",
    "OpenAIErrorDetail",
    "OpenAIErrorEnvelope",
    "OpenAIModelListResponse",
    "OpenAIModelObject",
    "OpenAIRagOptions",
    "OpenAIUsage",
    "RagCompletionResult",
    "authenticate_openai_caller",
    "build_chat_completion_response",
    "estimate_tokens",
    "execute_openai_rag_completion",
    "extract_query_and_prompt",
    "format_citations",
    "list_authorized_models",
    "openai_error_response",
    "resolve_target_model",
    "scoped_openai_caller",
    "stream_chat_completion_events",
]

_MODEL_PREFIX = "rag:"
_ALLOWED_FILTER_KEYS = frozenset(
    {
        "filter_source",
        "filter_doc_type",
        "filter_team",
        "filter_doc_year",
        "filter_corpus_type",
        "filter_business_unit",
        "filter_sheet_name",
        "filter_chunk_kind",
        "filter_group_label",
        "filter_absent_in",
        "filter_period",
        "filter_corpus_tags",
    }
)
_WORD_SPLIT_RE = re.compile(r"\S+\s*")


@dataclass(frozen=True)
class CallerAuthContext:
    org_scope: frozenset[str]
    org_roles: dict[str, str]
    principal: RequestPrincipal | None
    rate_limit_identity: str


def _authenticate_jwt_token(token: str) -> CallerAuthContext | None:
    if not is_jwt_configured():
        return None
    claims: AccessTokenClaims | None = decode_access_token(token)
    if claims is None or is_access_token_jti_denied(claims.jti):
        return None
    snapshot = load_user_scope_snapshot(claims.user_id)
    if snapshot is None or not snapshot.is_active:
        return None
    if snapshot.token_version != claims.token_version:
        return None
    if snapshot.is_platform_admin != claims.is_platform_admin:
        return None
    user = get_user_by_id(claims.user_id)
    if user is None:
        return None
    from local_rag.security.auth_policy import (
        mfa_enrollment_required,
        password_change_required_for_age,
    )

    if snapshot.must_change_password or password_change_required_for_age(user):
        raise OpenAICompatError(
            403,
            "Password change required.",
            error_type="permission_error",
            code="must_change_password",
        )
    if mfa_enrollment_required(user):
        raise OpenAICompatError(
            403,
            "MFA enrollment required.",
            error_type="permission_error",
            code="mfa_enrollment_required",
        )
    org_scope = frozenset({"*"}) if snapshot.is_platform_admin else snapshot.org_grants
    principal = principal_from_org_roles(
        user_id=user.id,
        is_platform_admin=user.is_platform_admin,
        email=user.email,
        org_roles=snapshot.org_roles,
    )
    return CallerAuthContext(
        org_scope=org_scope,
        org_roles={},
        principal=principal,
        rate_limit_identity=f"bearer:{user.id}",
    )


def authenticate_openai_caller(
    *,
    authorization: str | None,
    x_api_key: str | None,
) -> CallerAuthContext:
    """Authenticate caller via Org API Key (Bearer or X-API-Key) or User JWT."""
    explicit_api_key = (x_api_key or "").strip()
    bearer_token = resolve_bearer_token(authorization)

    if explicit_api_key:
        auth = authenticate_api_key(explicit_api_key)
        if auth is not None:
            return CallerAuthContext(
                org_scope=auth.org_scope,
                org_roles=auth.org_roles,
                principal=None,
                rate_limit_identity=f"key:{explicit_api_key}",
            )
        raise OpenAICompatError(
            401,
            "Invalid API key provided.",
            error_type="authentication_error",
            code="invalid_api_key",
        )

    if not bearer_token:
        raise OpenAICompatError(
            401,
            "Missing authentication credentials. Provide 'Authorization: Bearer <key_or_token>'.",
            error_type="authentication_error",
            code="missing_api_key",
        )

    api_key_auth = authenticate_api_key(bearer_token)
    if api_key_auth is not None:
        return CallerAuthContext(
            org_scope=api_key_auth.org_scope,
            org_roles=api_key_auth.org_roles,
            principal=None,
            rate_limit_identity=f"key:{bearer_token}",
        )

    jwt_auth = _authenticate_jwt_token(bearer_token)
    if jwt_auth is not None:
        return jwt_auth

    raise OpenAICompatError(
        401,
        "Invalid or expired API key or bearer token.",
        error_type="authentication_error",
        code="invalid_api_key",
    )


@contextmanager
def scoped_openai_caller(caller: CallerAuthContext, *, org_id: str | None = None) -> Iterator[None]:
    """Bind standard request auth/org contextvars for downstream RAG services."""
    bind_request_api_key_scope(caller.org_scope)
    bind_request_api_key_org_roles(caller.org_roles)
    principal_token = bind_request_principal(caller.principal)
    usage_token = bind_usage_accumulator(UsageAccumulator())
    org_token = set_active_org_id(org_id) if org_id else None
    try:
        yield
    finally:
        if org_token is not None:
            reset_active_org_id(org_token)
        reset_usage_accumulator(usage_token)
        reset_request_principal(principal_token)
        bind_request_api_key_scope(None)
        bind_request_api_key_org_roles(None)


def _allowed_org_ids(caller: CallerAuthContext, *, x_org_id: str | None = None) -> list[str]:
    ws = load_workspace()
    all_orgs = [org.id for org in list_organizations(ws)]
    allowed = all_orgs if "*" in caller.org_scope else [oid for oid in all_orgs if oid in caller.org_scope]
    requested_org = (x_org_id or "").strip()
    if requested_org:
        if requested_org not in allowed:
            raise OpenAICompatError(
                403,
                "You do not have access to the requested organization.",
                error_type="permission_error",
                param="X-Org-Id",
                code="org_access_denied",
            )
        return [requested_org]
    return allowed


def resolve_verified_org_id(
    caller: CallerAuthContext,
    *,
    x_org_id: str | None = None,
) -> str | None:
    """Validate optional X-Org-Id against caller membership before rate-limiting."""
    allowed = _allowed_org_ids(caller, x_org_id=x_org_id)
    if (x_org_id or "").strip():
        return allowed[0]
    return allowed[0] if len(allowed) == 1 else None


def list_authorized_models(
    caller: CallerAuthContext,
    *,
    x_org_id: str | None = None,
) -> list[OpenAIModelObject]:
    """List RAG projects accessible to the caller as OpenAI model objects."""
    ws = load_workspace()
    allowed_orgs = _allowed_org_ids(caller, x_org_id=x_org_id)
    now = int(time.time())
    models: list[OpenAIModelObject] = []
    seen_projects: set[str] = set()

    with scoped_openai_caller(caller):
        for oid in allowed_orgs:
            for pid in sorted(set(project_ids_for_org(oid, ws))):
                if pid in seen_projects or load_manifest(pid) is None:
                    continue
                try:
                    assert_project_read_access(pid)
                except AccessDeniedError:
                    continue
                seen_projects.add(pid)
                models.append(OpenAIModelObject(id=f"{_MODEL_PREFIX}{pid}", created=now, owned_by=oid))
    return models


def resolve_target_model(
    model: str,
    caller: CallerAuthContext,
    *,
    rag_options: OpenAIRagOptions | None = None,
    x_org_id: str | None = None,
) -> tuple[str, str, str]:
    """Resolve requested model into (project_id, org_id, canonical_model_id)."""
    authorized = list_authorized_models(caller, x_org_id=x_org_id)
    by_project = {m.id[len(_MODEL_PREFIX) :]: m for m in authorized}

    raw_target = (
        rag_options.project_id.strip()
        if rag_options is not None and rag_options.project_id and rag_options.project_id.strip()
        else model.strip()
    )
    candidate = raw_target[len(_MODEL_PREFIX) :].strip() if raw_target.startswith(_MODEL_PREFIX) else raw_target
    if candidate.lower().endswith("-agentic"):
        candidate = candidate[:-len("-agentic")].strip()

    if candidate.lower() in {"default", "rag:default", "rag-studio"}:
        if authorized:
            chosen = authorized[0]
            return chosen.id[len(_MODEL_PREFIX) :], chosen.owned_by, chosen.id
        raise OpenAICompatError(
            404,
            f"The model '{model}' does not exist or you do not have access to it.",
            error_type="invalid_request_error",
            param="model",
            code="model_not_found",
        )

    matched = by_project.get(candidate)
    if matched is None:
        raise OpenAICompatError(
            404,
            f"The model '{model}' does not exist or you do not have access to it.",
            error_type="invalid_request_error",
            param="model",
            code="model_not_found",
        )
    return candidate, matched.owned_by, matched.id


def _extract_message_text(content: str | list[dict[str, Any]] | None) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    parts = [
        block["text"].strip()
        for block in content
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str) and block["text"].strip()
    ]
    return "\n".join(parts)


def extract_query_and_prompt(messages: list[OpenAIChatMessage]) -> tuple[str, str]:
    """Return (latest_user_query, combined_prompt_text_for_usage)."""
    user_indices = [idx for idx, msg in enumerate(messages) if msg.role == "user"]
    if not user_indices:
        raise OpenAICompatError(
            400,
            "At least one message with role 'user' is required.",
            error_type="invalid_request_error",
            param="messages",
            code="invalid_messages",
        )
    latest_query = _extract_message_text(messages[user_indices[-1]].content)
    if not latest_query:
        raise OpenAICompatError(
            400,
            "The latest user message content must not be empty.",
            error_type="invalid_request_error",
            param="messages",
            code="invalid_messages",
        )
    rendered_turns = [
        f"{msg.role}: {text}"
        for msg in messages[-8:]
        if (text := _extract_message_text(msg.content))
    ]
    return latest_query[:4000], "\n".join(rendered_turns)


def format_question_with_history(
    messages: list[OpenAIChatMessage],
    *,
    max_prior_turns: int = 6,
    max_total_chars: int = 4000,
) -> str:
    """Include bounded prior user/assistant turns separated from retrieved context."""
    user_indices = [idx for idx, msg in enumerate(messages) if msg.role == "user"]
    if not user_indices:
        return ""
    last_idx = user_indices[-1]
    latest_query = _extract_message_text(messages[last_idx].content)
    prior_turns: list[str] = []
    for msg in messages[:last_idx]:
        if msg.role not in {"user", "assistant"}:
            continue
        text = _extract_message_text(msg.content)
        if text:
            prior_turns.append(f"{msg.role}: {text[:400]}")
    if not prior_turns:
        return latest_query[:max_total_chars]
    selected = prior_turns[-max_prior_turns:]
    header = "<conversation_history>\n" + "\n".join(selected) + "\n</conversation_history>\nCurrent question: "
    avail_for_q = max(200, max_total_chars - len(header))
    if len(header) + len(latest_query) > max_total_chars:
        budget_hist = max(0, max_total_chars - len(latest_query) - 80)
        trimmed_hist = "\n".join(selected)[-budget_hist:] if budget_hist > 0 else ""
        if trimmed_hist:
            return f"<conversation_history>\n{trimmed_hist}\n</conversation_history>\nCurrent question: {latest_query}"[:max_total_chars]
        return latest_query[:max_total_chars]
    return f"{header}{latest_query[:avail_for_q]}"


def estimate_tokens(text: str) -> int:
    stripped = (text or "").strip()
    return max(1, (len(stripped) + 3) // 4) if stripped else 0


def _build_generate_request(
    question: str,
    rag_options: OpenAIRagOptions | None,
    *,
    agentic: bool = False,
    agentic_max_steps: int = 3,
) -> GenerateRequest:
    kwargs: dict[str, Any] = {
        "question": question,
        "max_results": rag_options.top_k if (rag_options and rag_options.top_k) else 5,
        "agentic": agentic,
        "agentic_max_steps": max(1, min(int(agentic_max_steps), 4)),
    }
    if rag_options and isinstance(rag_options.filters, dict):
        for key, value in rag_options.filters.items():
            if key in _ALLOWED_FILTER_KEYS and value is not None:
                kwargs[key] = value
    return GenerateRequest(**kwargs)


def format_citations(results: list[dict[str, Any]]) -> list[OpenAICitation]:
    citations: list[OpenAICitation] = []
    for idx, item in enumerate(results, start=1):
        if not isinstance(item, dict):
            continue
        raw_score = item.get("rerank_score")
        if raw_score is None:
            raw_score = item.get("vector_score", 0.0)
        try:
            score = round(float(raw_score), 4)
        except (TypeError, ValueError):
            score = 0.0
        snippet = str(item.get("document") or "").strip()
        if len(snippet) > 320:
            snippet = snippet[:317].rstrip() + "..."
        from local_rag.ingest.pdf_layout import parse_bboxes_metadata

        bboxes = parse_bboxes_metadata(item.get("bboxes"))
        section_heading = str(item.get("section_heading") or "").strip() or None
        citations.append(
            OpenAICitation(
                index=idx,
                source=str(item.get("source") or "unknown"),
                page=item.get("page"),
                score=score,
                snippet=snippet,
                bboxes=bboxes,
                section_heading=section_heading,
            )
        )
    return citations


@dataclass(frozen=True)
class RagCompletionResult:
    completion_id: str
    created: int
    model: str
    project_id: str
    org_id: str
    answer: str
    citations: list[OpenAICitation]
    usage: OpenAIUsage
    include_citations: bool
    faithfulness: dict[str, Any] | None = None
    agentic_trace: dict[str, Any] | None = None


def prepare_openai_completion_context(
    req: OpenAIChatCompletionRequest,
    caller: CallerAuthContext,
    *,
    x_org_id: str | None = None,
) -> dict[str, Any]:
    """Validate model/auth/messages and build the generate request payload."""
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


async def execute_openai_rag_completion(
    req: OpenAIChatCompletionRequest,
    caller: CallerAuthContext,
    *,
    x_org_id: str | None = None,
) -> RagCompletionResult:
    """Resolve model, run real org/project-scoped RAG retrieval & generation, and package result."""
    ctx = prepare_openai_completion_context(req, caller, x_org_id=x_org_id)
    project_id = ctx["project_id"]
    org_id = ctx["org_id"]
    canonical_model = ctx["canonical_model"]
    gen_req = ctx["gen_req"]
    prompt_text = ctx["prompt_text"]
    include_citations = ctx["include_citations"]

    with scoped_openai_caller(caller, org_id=org_id):
        try:
            payload = await run_project_generate(project_id, gen_req)
        except HTTPException as exc:
            if exc.status_code == 503:
                log.info("[openai-compat] KB not ready for project=%s; grounded fallback", project_id)
                payload = {"answer": "Information not found in knowledge base.", "results": []}
            elif exc.status_code == 404:
                raise OpenAICompatError(
                    404,
                    f"The model '{req.model}' does not exist or you do not have access to it.",
                    error_type="invalid_request_error",
                    param="model",
                    code="model_not_found",
                ) from exc
            elif exc.status_code == 403:
                raise OpenAICompatError(
                    403,
                    "You do not have permission to query this model.",
                    error_type="permission_error",
                    code="access_denied",
                ) from exc
            elif exc.status_code == 400:
                raise OpenAICompatError(
                    400,
                    str(exc.detail),
                    error_type="invalid_request_error",
                    code="invalid_request",
                ) from exc
            else:
                raise OpenAICompatError(
                    exc.status_code,
                    str(exc.detail),
                    error_type="server_error",
                    code="upstream_error",
                ) from exc

    answer = str(payload.get("answer") or "Information not found in knowledge base.")
    raw_results = payload.get("results") if isinstance(payload.get("results"), list) else []
    citations = format_citations(raw_results) if include_citations else []
    raw_faithfulness = payload.get("faithfulness")
    faithfulness = raw_faithfulness if isinstance(raw_faithfulness, dict) else None
    raw_trace = payload.get("agentic_trace")
    agentic_trace = raw_trace if isinstance(raw_trace, dict) else None

    prompt_tokens = estimate_tokens(prompt_text)
    completion_tokens = estimate_tokens(answer)
    return RagCompletionResult(
        completion_id=f"chatcmpl-{uuid.uuid4().hex[:24]}",
        created=int(time.time()),
        model=canonical_model,
        project_id=project_id,
        org_id=org_id,
        answer=answer,
        citations=citations,
        usage=OpenAIUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
        include_citations=include_citations,
        faithfulness=faithfulness,
        agentic_trace=agentic_trace,
    )


def build_chat_completion_response(result: RagCompletionResult) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": result.completion_id,
        "object": "chat.completion",
        "created": result.created,
        "model": result.model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": result.answer},
                "finish_reason": "stop",
            }
        ],
        "usage": result.usage.model_dump(),
    }
    if result.include_citations:
        body["citations"] = [c.model_dump() for c in result.citations]
    if result.faithfulness is not None:
        body["faithfulness"] = result.faithfulness
    if result.agentic_trace is not None:
        body["agentic_trace"] = result.agentic_trace
    return body


def _chunk_answer_for_sse(answer: str, *, words_per_chunk: int = 6) -> list[str]:
    pieces = _WORD_SPLIT_RE.findall(answer)
    if not pieces:
        return [answer] if answer else []
    return ["".join(pieces[i : i + words_per_chunk]) for i in range(0, len(pieces), words_per_chunk)]


async def stream_chat_completion_events(result: RagCompletionResult) -> AsyncIterator[str]:
    """Yield OpenAI-spec SSE chat.completion.chunk frames followed by [DONE]."""
    base = {
        "id": result.completion_id,
        "object": "chat.completion.chunk",
        "created": result.created,
        "model": result.model,
    }
    yield f"data: {json.dumps({**base, 'choices': [{'index': 0, 'delta': {'role': 'assistant'}, 'finish_reason': None}]})}\n\n"
    for piece in _chunk_answer_for_sse(result.answer):
        yield f"data: {json.dumps({**base, 'choices': [{'index': 0, 'delta': {'content': piece}, 'finish_reason': None}]})}\n\n"
    final_frame: dict[str, Any] = {
        **base,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        "usage": result.usage.model_dump(),
    }
    if result.include_citations:
        final_frame["citations"] = [c.model_dump() for c in result.citations]
    if result.faithfulness is not None:
        final_frame["faithfulness"] = result.faithfulness
    if result.agentic_trace is not None:
        final_frame["agentic_trace"] = result.agentic_trace
    yield f"data: {json.dumps(final_frame)}\n\n"
    yield "data: [DONE]\n\n"
