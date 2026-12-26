"""Project-scoped answer generation (warm registry or cold manifest scope)."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi import HTTPException, Request

from api.errors import raise_from_exception

from local_rag import llm, vectorstore
from local_rag.generation.pipeline import GenerationPipeline
from local_rag.generation.prompts import build_user_message
from local_rag.generation.runtime import generation_llm_env
from api.services.index_filter_bridge import index_filter_from_request
from api.services.retrieval_metadata import retrieval_metadata_payload
from local_rag.project.loader import load_manifest
from local_rag.project_scope import project_runtime_scope
from local_rag.retrieval import execute_retrieval_strict
from local_rag.retrieval.errors import EmptyKBError, KBNotReadyError
from local_rag.generation.status import (
    GENERATION_FAILED_PREFIX,
    RETRIEVAL_NO_LLM_STATUSES,
    resolve_generation_api_status,
)
from local_rag.eval.faithfulness import evaluate_faithfulness
from local_rag.tool_output_sanitize import sanitize_generation_answer
from api.models import ChunkResult
from api.routes.generate import GenerateRequest
from api.services.project_runtime import get_registry
from local_rag.logger import log
from local_rag.workspace.access import AccessDeniedError, assert_project_read_access

_SSE_PREFIX = "data: "
_KB_NOT_READY_DETAIL = "Knowledge base is not ready. Index documents first."


def _where_from_request_for_project(req: GenerateRequest, project_id: str, manifest: object) -> dict | None:
    from local_rag.org.storage import require_project_org_id, resolve_vector_index_for_project

    manifest_index = getattr(manifest, "index", None) if hasattr(manifest, "index") else None
    resolve_vector_index_for_project(project_id, manifest_index)
    org_id = require_project_org_id(project_id)
    return index_filter_from_request(req, org_id=org_id, project_scope=project_id)


def _generate_metadata_dict(outcome: object, *, generation_ms: float) -> dict[str, Any]:
    meta = outcome.metadata
    payload = retrieval_metadata_payload(meta)
    payload.update(
        {
            "variant_count": meta.variant_count,
            "variant_failures": meta.variant_failures,
            "candidate_count": meta.candidate_count,
            "rerank_count": meta.rerank_count,
            "source_count": meta.source_count,
            "retrieval_ms": meta.retrieval_ms,
            "rerank_ms": meta.rerank_ms,
            "total_ms": meta.total_ms,
            "top_score": meta.top_score,
            "generation_ms": generation_ms,
            "answer_chars": 0,
        }
    )
    return payload


def _no_match_payload(
    req: GenerateRequest,
    outcome: object,
    *,
    agentic_trace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ranked = outcome.results
    sources = list({r.source for r in ranked})
    no_match_answer = "Information not found in knowledge base."
    return {
        "question": req.question,
        "answer": no_match_answer,
        "sources": sources,
        "results": [],
        "status": resolve_generation_api_status(outcome.status, no_match_answer),
        "message": outcome.message,
        "metadata": _generate_metadata_dict(outcome, generation_ms=0.0),
        "faithfulness": evaluate_faithfulness(no_match_answer, ranked).to_dict(),
        **({"agentic_trace": agentic_trace} if agentic_trace is not None else {}),
    }


def _results_payload(
    req: GenerateRequest,
    outcome: object,
    answer: str | None,
    *,
    generation_ms: float,
    agentic_trace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ranked = outcome.results
    sources = list({r.source for r in ranked})
    results = [ChunkResult.from_search_result(r).model_dump() for r in ranked]
    safe_answer = sanitize_generation_answer(answer)
    return {
        "question": req.question,
        "answer": safe_answer,
        "sources": sources,
        "results": results,
        "status": resolve_generation_api_status(outcome.status, answer),
        "message": outcome.message,
        "metadata": _generate_metadata_dict(outcome, generation_ms=generation_ms),
        "faithfulness": evaluate_faithfulness(safe_answer, ranked).to_dict(),
        **({"agentic_trace": agentic_trace} if agentic_trace is not None else {}),
    }


def _manifest_dict_for_project(project_id: str) -> tuple[dict[str, Any], object | None, object | None]:
    """Return manifest dict and optional warm (manifest, snapshot, rag_ctx)."""
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    manifest_dict = manifest.to_dict()
    registry = get_registry()
    if registry.is_running(project_id):
        entry = registry.get_running(project_id)
        return manifest_dict, entry.manifest, entry
    return manifest_dict, manifest, None


def _assert_project_read_access(project_id: str) -> None:
    try:
        assert_project_read_access(project_id)
    except AccessDeniedError as exc:
        from api.safe_errors import ACCESS_DENIED_DETAIL

        log.warning("[security] Project read access denied project_id=%s reason=%s", project_id, exc)
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc


def _ensure_vectorstore_ready() -> None:
    if not vectorstore.is_ready():
        raise HTTPException(status_code=503, detail=_KB_NOT_READY_DETAIL)


async def _retrieve_and_build_payload(
    project_id: str,
    req: GenerateRequest,
    manifest_dict: dict[str, Any],
    warm: object | None,
    where: dict | None,
) -> dict[str, Any]:
    from local_rag.org.storage import require_project_org_id

    org_id = require_project_org_id(project_id)
    pipeline = GenerationPipeline(
        manifest_dict,
        ctx=warm.rag_ctx if warm is not None else None,
        org_id=org_id,
    )
    agentic_trace: dict[str, Any] | None = None
    if getattr(req, "agentic", False):
        from local_rag.retrieval.agentic import run_agentic_retrieval

        agentic_res = await asyncio.to_thread(
            run_agentic_retrieval,
            question=req.question,
            org_id=org_id,
            project_id=project_id,
            max_results=req.max_results,
            where=where,
            rag_ctx=warm.rag_ctx if warm is not None else None,
            max_steps=getattr(req, "agentic_max_steps", 3),
        )
        outcome = agentic_res.outcome
        agentic_trace = agentic_res.trace.to_dict()
        result = None
        if outcome.status not in RETRIEVAL_NO_LLM_STATUSES and pipeline.config.enabled:
            try:
                context = pipeline.compile_context(outcome.results)
                user_message = build_user_message(
                    user_template=pipeline.config.user_template,
                    question=req.question,
                    context=context,
                )
                t0 = time.perf_counter()
                with generation_llm_env(pipeline.config, org_id=org_id):
                    raw_ans = await llm.generate_async(
                        req.question,
                        context,
                        system=pipeline.config.effective_system_prompt(),
                        user_message=user_message,
                        max_tokens=pipeline.config.max_output_tokens,
                        temperature=pipeline.config.temperature,
                    )
                from local_rag.generation.grounding import finalize_generated_answer

                gen_answer = finalize_generated_answer(raw_ans, context)
                gen_ms = (time.perf_counter() - t0) * 1000
            except Exception as exc:
                from api.safe_errors import LLM_UNAVAILABLE_DETAIL

                log.warning("[generation] Agentic LLM call failed project=%s: %s", project_id, exc)
                raise HTTPException(status_code=502, detail=LLM_UNAVAILABLE_DETAIL) from exc
        else:
            gen_answer = None
            gen_ms = 0.0
    else:
        try:
            result = await pipeline.retrieve_and_generate(
                question=req.question,
                max_results=req.max_results,
                where=where,
                query_variants=req.query_variants or None,
            )
        except ValueError as exc:
            raise_from_exception(exc, status_code=400)
        except Exception as exc:
            from api.safe_errors import LLM_UNAVAILABLE_DETAIL

            log.warning("[generation] LLM call failed project=%s: %s", project_id, exc)
            raise HTTPException(status_code=502, detail=LLM_UNAVAILABLE_DETAIL) from exc
        outcome = result.outcome
        gen_answer = result.answer
        gen_ms = result.generation_ms
    from local_rag.retrieval.http_audit import audit_retrieval_outcome

    audit_retrieval_outcome(
        tool="project_generate",
        query=req.question,
        outcome=outcome,
        extra={"project_id": project_id},
    )
    if outcome.status in RETRIEVAL_NO_LLM_STATUSES:
        return _no_match_payload(req, outcome, agentic_trace=agentic_trace)
    if gen_answer is None:
        from local_rag.generation.extractive import synthesize_extractive_answer

        extractive = synthesize_extractive_answer(req.question, outcome.results)
        safe_extractive = sanitize_generation_answer(extractive)
        return _results_payload(req, outcome, safe_extractive, generation_ms=gen_ms, agentic_trace=agentic_trace)
    return _results_payload(req, outcome, gen_answer, generation_ms=gen_ms, agentic_trace=agentic_trace)


async def _run_project_generate_scoped(
    *,
    project_id: str,
    req: GenerateRequest,
    manifest_dict: dict[str, Any],
    manifest_obj: object,
    warm: object | None,
    where: dict | None,
) -> dict[str, Any]:
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.org.storage import require_project_org_id

    org_token = set_active_org_id(require_project_org_id(project_id))
    try:
        return await _run_project_generate_scoped_inner(
            project_id=project_id,
            req=req,
            manifest_dict=manifest_dict,
            manifest_obj=manifest_obj,
            warm=warm,
            where=where,
        )
    finally:
        reset_active_org_id(org_token)


async def _run_project_generate_scoped_inner(
    *,
    project_id: str,
    req: GenerateRequest,
    manifest_dict: dict[str, Any],
    manifest_obj: object,
    warm: object | None,
    where: dict | None,
) -> dict[str, Any]:
    if warm is not None:
        with project_runtime_scope(warm.manifest, warm.snapshot):
            _ensure_vectorstore_ready()
            return await _retrieve_and_build_payload(
                project_id, req, manifest_dict, warm, where
            )
    with project_runtime_scope(manifest_obj):
        from local_rag import config as core_config

        def _cold_load() -> None:
            core_config.reload_runtime_config()
            vectorstore.load()

        await asyncio.to_thread(_cold_load)
        _ensure_vectorstore_ready()
        return await _retrieve_and_build_payload(
            project_id, req, manifest_dict, warm, where
        )


async def run_project_generate(project_id: str, req: GenerateRequest) -> dict[str, Any]:
    _assert_project_read_access(project_id)
    manifest_dict, manifest_obj, warm = _manifest_dict_for_project(project_id)
    scope_manifest = warm.manifest if warm is not None else manifest_obj
    where = _where_from_request_for_project(req, project_id, scope_manifest)
    return await _run_project_generate_scoped(
        project_id=project_id,
        req=req,
        manifest_dict=manifest_dict,
        manifest_obj=manifest_obj,
        warm=warm,
        where=where,
    )


async def project_generate_event_stream(
    project_id: str,
    req: GenerateRequest,
    *,
    request: Request | None = None,
) -> AsyncIterator[str]:
    _assert_project_read_access(project_id)
    manifest_dict, manifest_obj, warm = _manifest_dict_for_project(project_id)
    scope_manifest = warm.manifest if warm is not None else manifest_obj
    where = _where_from_request_for_project(req, project_id, scope_manifest)
    from local_rag.org.storage import require_project_org_id

    org_id = require_project_org_id(project_id)
    scope_snapshot = warm.snapshot if warm is not None else None
    rag_ctx = warm.rag_ctx if warm is not None else None

    from local_rag.org.context import reset_active_org_id, set_active_org_id

    org_token = set_active_org_id(org_id)
    try:
      from api.services.sse_helpers import is_client_disconnected, run_blocking_with_keepalive

      def _load_and_retrieve() -> tuple[Any, dict[str, Any] | None]:
          t_org = set_active_org_id(org_id)
          try:
              with project_runtime_scope(scope_manifest, scope_snapshot):
                  if warm is None:
                      from local_rag import config as core_config
                      core_config.reload_runtime_config()
                      vectorstore.load()
                  if not vectorstore.is_ready():
                      raise KBNotReadyError("Knowledge base is not ready. Run ingest first.")
                  if getattr(req, "agentic", False):
                      from local_rag.retrieval.agentic import run_agentic_retrieval

                      agentic_res = run_agentic_retrieval(
                          question=req.question,
                          org_id=org_id,
                          project_id=project_id,
                          max_results=req.max_results,
                          where=where,
                          rag_ctx=rag_ctx,
                          max_steps=getattr(req, "agentic_max_steps", 3),
                      )
                      return agentic_res.outcome, agentic_res.trace.to_dict()
                  return (
                      execute_retrieval_strict(
                          query=req.question,
                          max_results=req.max_results,
                          where=where,
                          query_variants=req.query_variants or None,
                          ctx=rag_ctx,
                      ),
                      None,
                  )
          finally:
              reset_active_org_id(t_org)

      with project_runtime_scope(scope_manifest, scope_snapshot):
          outcome = None
          agentic_trace: dict[str, Any] | None = None
          try:
              try:
                  retrieved = None
                  async for kind, val in run_blocking_with_keepalive(
                      _load_and_retrieve,
                      request=request,
                  ):
                      if kind == "disconnected":
                          return
                      if kind == "keepalive":
                          yield val
                      elif kind == "result":
                          retrieved = val
                  if retrieved is None:
                      return
                  outcome, agentic_trace = retrieved
              except KBNotReadyError:
                  msg = "Knowledge base is not ready. Run ingest first."
                  yield f"{_SSE_PREFIX}{json.dumps({'type': 'error', 'code': 'kb_not_ready', 'error': msg, 'detail': msg})}\n\n"
                  return
              except EmptyKBError:
                  msg = "Knowledge base is empty. Upload documents first."
                  yield f"{_SSE_PREFIX}{json.dumps({'type': 'error', 'code': 'kb_empty', 'error': msg, 'detail': msg})}\n\n"
                  return
              from local_rag.retrieval.http_audit import audit_retrieval_outcome

              audit_retrieval_outcome(
                  tool="project_generate_stream",
                  query=req.question,
                  outcome=outcome,
                  extra={"project_id": project_id},
              )
              if outcome.status in RETRIEVAL_NO_LLM_STATUSES:
                  yield f"{_SSE_PREFIX}{json.dumps({'type': 'done', **_no_match_payload(req, outcome, agentic_trace=agentic_trace)})}\n\n"
                  return
              pipeline = GenerationPipeline(manifest_dict, ctx=rag_ctx, org_id=org_id)
              gen_cfg = pipeline.config
              if not gen_cfg.enabled:
                  from local_rag.generation.extractive import synthesize_extractive_answer

                  extractive = synthesize_extractive_answer(req.question, outcome.results)
                  safe_extractive = sanitize_generation_answer(extractive)
                  yield f"{_SSE_PREFIX}{json.dumps({'type': 'token', 'text': safe_extractive})}\n\n"
                  payload = _results_payload(req, outcome, safe_extractive, generation_ms=0.0, agentic_trace=agentic_trace)
                  yield f"{_SSE_PREFIX}{json.dumps({'type': 'done', **payload})}\n\n"
                  return
              context = pipeline.compile_context(outcome.results)
              user_message = build_user_message(
                  user_template=gen_cfg.user_template,
                  question=req.question,
                  context=context,
              )
              from local_rag.security.stream_pii import StreamingPiiRedactor

              t0 = time.perf_counter()
              answer_parts: list[str] = []
              redactor = StreamingPiiRedactor()
              with generation_llm_env(gen_cfg, org_id=org_id):
                  async for token in llm.generate_stream_async(
                      req.question,
                      context,
                      system=gen_cfg.effective_system_prompt(),
                      user_message=user_message,
                      max_tokens=gen_cfg.max_output_tokens,
                      temperature=gen_cfg.temperature,
                  ):
                      if await is_client_disconnected(request):
                          return
                      answer_parts.append(token)
                      safe_tok = redactor.feed(token)
                      if safe_tok:
                          yield f"{_SSE_PREFIX}{json.dumps({'type': 'token', 'text': safe_tok})}\n\n"
              tail_tok = redactor.flush()
              if tail_tok:
                  yield f"{_SSE_PREFIX}{json.dumps({'type': 'token', 'text': tail_tok})}\n\n"
              from local_rag.generation.grounding import finalize_generated_answer

              answer = finalize_generated_answer("".join(answer_parts), context)
              generation_ms = (time.perf_counter() - t0) * 1000
              payload = _results_payload(req, outcome, answer, generation_ms=generation_ms, agentic_trace=agentic_trace)
              yield f"{_SSE_PREFIX}{json.dumps({'type': 'done', **payload})}\n\n"
          except Exception as exc:
              from api.safe_errors import LLM_UNAVAILABLE_DETAIL

              log.warning("Project generate stream failed project_id=%s error=%s", project_id, exc)
              if outcome is None:
                  yield (
                      _SSE_PREFIX
                      + json.dumps({"type": "error", "error": LLM_UNAVAILABLE_DETAIL, "detail": LLM_UNAVAILABLE_DETAIL})
                      + "\n\n"
                  )
                  return
              fail_answer = f"{GENERATION_FAILED_PREFIX} {LLM_UNAVAILABLE_DETAIL}"
              payload = _results_payload(req, outcome, fail_answer, generation_ms=0.0, agentic_trace=agentic_trace)
              yield f"{_SSE_PREFIX}{json.dumps({'type': 'done', **payload})}\n\n"

    finally:
        reset_active_org_id(org_token)
