"""Multi-tenant MCP gateway (streamable HTTP only)."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from api.services.org_query import (
    OrgQueryFilters,
    build_chroma_where,
    run_org_search,
)
from local_rag import vectorstore
from local_rag.core.app import RAGApp
from local_rag.formatters import compile_xml_context
from local_rag.inference.hf_offline import configure_hf_offline
from local_rag.inference.mcp_security import assert_mcp_local_inference_stack
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError
from local_rag.org.kb_status import read_org_kb_status
from local_rag.org.request_scope import org_request_scope, resolve_effective_org_id
from local_rag.org.storage import org_vector_db_path
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.org import list_organizations
from services.mcp_gateway.org_header import McpOrgHeaderMiddleware
from local_rag.retrieval_audit import log_retrieval_event
from local_rag.security.log_policy import format_query_for_log
from services.mcp_gateway.auth import McpAuthMiddleware
from api.middleware.correlation_id import CorrelationIdMiddleware
from api.middleware.request_log import RequestLoggingMiddleware
from api.middleware.security_headers import SecurityHeadersMiddleware
from services.mcp_gateway.rate_limit import McpRateLimitMiddleware
from services.mcp_gateway.config import mcp_host, mcp_port, require_streamable_http_transport
from services.mcp_gateway.context_profile import resolve_mcp_context_profile
from services.mcp_gateway.rbac import assert_mcp_org_member, assert_mcp_org_reader, assert_mcp_org_scoped_credential
from services.mcp_gateway.tools import register_admin_tools
from services.mcp_gateway.tools._common import MCP_LOADING_MESSAGE

_GATEWAY_DIR = Path(__file__).resolve().parent
_INSTRUCTIONS_PATH = _GATEWAY_DIR / "prompts" / "mcp_instructions.md"
_TOOL_ENFORCEMENT_PATH = _GATEWAY_DIR / "prompts" / "mcp_tool_enforcement.md"
_FINAL_TOP_N = 15
_MCP_NO_MATCH_TOP_N = 8
_startup_done = threading.Event()
_rag_app: RAGApp | None = None


def _load_instructions() -> str:
    return _INSTRUCTIONS_PATH.read_text(encoding="utf-8")


_tool_enforcement_cache: str | None = None


def _load_tool_enforcement() -> str:
    """Per-call rules prepended to every search_org_knowledge result."""
    global _tool_enforcement_cache
    if _tool_enforcement_cache is None:
        _tool_enforcement_cache = _TOOL_ENFORCEMENT_PATH.read_text(encoding="utf-8").strip()
    return _tool_enforcement_cache


def _enforce_search_tool_output(body: str, *, org_id: str | None = None) -> str:
    """Wrap retrieval payload with platform directives separate from data."""
    from local_rag.formatting.xml_delimited import wrap_mcp_tool_output
    from local_rag.prompt.defaults import platform_mcp_tool_enforcement
    from local_rag.prompt import resolve_prompt_config_uncached

    enforcement = platform_mcp_tool_enforcement()
    org_instructions = ""
    if org_id:
        resolved = resolve_prompt_config_uncached(org_id=org_id)
        org_instructions = resolved.prompts.mcp_instructions.strip()
    directive_parts = [part for part in (enforcement, org_instructions) if part]
    directive = "\n\n".join(directive_parts)
    return wrap_mcp_tool_output(directive=directive, data=body)


def _validate_workspace_org_storage() -> None:
    from local_rag.org.storage_validation import workspace_org_storage_errors

    errors = workspace_org_storage_errors()
    for message in errors:
        log.error("MCP gateway: %s", message)
    if errors:
        raise SystemExit(
            "MCP gateway refused to start: workspace collections must use "
            "projects/_workspace/orgs/{org_id}/vector_db (org-unified storage).",
        )


def _thin_proxy_mode() -> bool:
    if os.getenv("MCP_THIN_PROXY", "").strip().lower() in {"1", "true", "yes"}:
        return True
    return bool(os.getenv("EMBEDDING_SERVER_URL", "").strip())


def _preload() -> None:
    global _rag_app
    configure_hf_offline()
    require_streamable_http_transport()
    if _thin_proxy_mode():
        _validate_workspace_org_storage()
        log.info("MCP gateway ready (thin proxy â€” RAGApp preload skipped; retrieval in-process).")
        _startup_done.set()
        return
    assert_mcp_local_inference_stack()
    _validate_workspace_org_storage()
    _rag_app = RAGApp()
    if not _rag_app.startup(apply_active_project=False):
        log.error("MCP gateway: RAGApp startup failed (models or vector store).")
        raise SystemExit(1)
    log.info("MCP gateway ready (streamable HTTP, multi-org per tool org_id).")
    _startup_done.set()


def _gateway() -> FastMCP:
    return FastMCP(
        "smartd-org-kb",
        instructions=_load_instructions(),
        host=mcp_host(),
        port=mcp_port(),
    )


mcp = _gateway()

register_admin_tools(mcp, startup_done=_startup_done)


@mcp.custom_route("/health", methods=["GET"], include_in_schema=False)
async def health(_request: Request) -> PlainTextResponse:
    ready = _startup_done.is_set()
    return PlainTextResponse("ok" if ready else "starting", status_code=200 if ready else 503)


@mcp.tool()
def list_workspace_organizations() -> str:
    """List workspace organizations (org_id and display_name) for MCP client setup."""
    if not _startup_done.is_set():
        return MCP_LOADING_MESSAGE
    try:
        from local_rag.db.audit import audit_log
        from local_rag.org.mcp_default_org import get_default_mcp_org_id
        from local_rag.security.api_key_registry import get_request_api_key_scope

        records = list_organizations()
        scope = get_request_api_key_scope()
        if scope is not None and "*" not in scope:
            records = [r for r in records if r.id in scope]
    except Exception as exc:
        return f"[ERROR] {exc}"
    if not records:
        return "[EMPTY] No organizations in workspace."
    audit_org = get_default_mcp_org_id() or (records[0].id if len(records) == 1 else "")
    if audit_org:
        audit_log(action="mcp_list_orgs", org_id=audit_org, resource_type="organization", metadata={"count": len(records)})
    lines = ["Organizations:", ""]
    for record in records:
        lines.append(f"- {record.display_name} (org_id={record.id})")
    return "\n".join(lines)


def _personal_mcp_connection_body(
    org_id: str,
    display_name: str,
    principal: Any,
) -> str:
    from local_rag.db.audit import audit_log
    from local_rag.org.mcp_snippet import build_org_mcp_snippet
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.personal_api_keys import get_or_create_active_personal_key

    key_id, secret, created = get_or_create_active_personal_key(
        org_id,
        user_id=principal.user_id,
    )
    if created and secret:
        invalidate_api_key_cache()
    placeholder = secret or "<SMARTD_API_KEY>"
    snippet = build_org_mcp_snippet(
        org_id,
        display_name=display_name,
        api_key_placeholder=placeholder,
    )
    audit_log(
        action="mcp_connection_details",
        org_id=org_id,
        resource_type="mcp_connection",
        metadata={"key_id": key_id, "created": created},
    )
    if created and secret:
        note = "Personal API key created. Copy the snippet now; the secret will not be shown again."
    else:
        note = "Using existing personal API key. Rotate via my-api-keys if you need a new secret."
    return note + "\n\n" + json.dumps(snippet, indent=2)


def _anonymous_mcp_connection_body(org_id: str, display_name: str) -> str:
    from local_rag.org.mcp_snippet import build_org_mcp_snippet

    snippet = build_org_mcp_snippet(org_id, display_name=display_name)
    return (
        "API-key authentication: use your configured X-API-Key header (secret not echoed).\n\n"
        + json.dumps(snippet, indent=2)
    )


def _get_my_mcp_connection_impl(startup_done: threading.Event, org_id: str = "") -> str:
    """Return MCP HTTP connection details for the authenticated user."""
    if not startup_done.is_set():
        return MCP_LOADING_MESSAGE
    try:
        org_id = resolve_effective_org_id(org_id)
    except ValueError as exc:
        return f"[ERROR] {exc}"
    if deny := assert_mcp_org_scoped_credential(org_id):
        return deny
    if deny := assert_mcp_org_member(org_id):
        return deny
    from local_rag.security.request_principal import get_request_principal
    from local_rag.workspace.loader import load_workspace

    manifest = load_workspace(create_if_missing=False)
    record = manifest.organization_by_id(org_id) if manifest else None
    display_name = record.display_name if record else org_id
    principal = get_request_principal()
    if principal is not None and principal.user_id:
        return _personal_mcp_connection_body(org_id, display_name, principal)
    return _anonymous_mcp_connection_body(org_id, display_name)


class _SearchHit:
    def __init__(self, row: dict[str, Any]) -> None:
        self.document = row.get("document") or ""
        self.source = row.get("source") or "Unknown"
        self.page = row.get("page", "?")
        self.corpus_type = row.get("corpus_type") or ""
        self.rerank_score = float(row.get("score") or 0.0)


def _search_hits_from_results(results: list[dict[str, Any]]) -> list[_SearchHit]:
    return [_SearchHit(row) for row in results]


def _search_status_error(status: str, message: str) -> str | None:
    if status in {
        "scope_not_found",
        "empty_scope",
        "kb_not_ready",
        "empty_kb",
        "retrieval_error",
        "org_stopped",
        "isolation_error",
    }:
        return f"[{status.upper()}] {message}"
    return None


def _search_not_found_body(org_id: str, query: str) -> str:
    return (
        f"[NOT_FOUND] No passages for org_id={org_id!r} query={query!r}\n"
        "Write exactly: Information not found in knowledge base.\n"
        "Run 2â€“3 more searches with different queries before accepting NOT_FOUND."
    )


def _search_no_match_body(
    *,
    query: str,
    top_score: float,
    confidence_threshold: float,
    confidence_margin: float,
    formatted: str,
) -> str:
    header = (
        f"[NOT_FOUND â€” LOW CONFIDENCE CANDIDATES] Automated gate did not pass for query={query!r}\n"
        f"top_score={top_score:.3f}; confidence_threshold={confidence_threshold:.3f}; "
        f"confidence_margin={confidence_margin:.3f}\n"
        "If passages below accurately answer the question: draft from them only; "
        "append [HUMAN APPROVAL REQUIRED â€” KB-backed answer; low confidence score]. "
        "Do NOT add facts from pre-training. "
        "Use 'Information not found in knowledge base.' only if clearly off-topic after extra searches."
    )
    return (
        f"{header}\n\nCandidate passages (below automated threshold â€” judge relevance from content):\n"
        f"{formatted}"
    )


def _search_ok_body(
    *,
    org_id: str,
    query: str,
    ranked_count: int,
    status: str,
    top_score: float,
    confidence_threshold: float,
    confidence_margin: float,
    total_ms: float,
    used_rescue: bool,
    formatted: str,
) -> str:
    return (
        f"Retrieved {ranked_count} passage(s) for org_id={org_id!r} query={query!r}\n"
        f"Status={status}; top_score={top_score:.3f}; confidence_threshold={confidence_threshold:.3f}; "
        f"confidence_margin={confidence_margin:.3f}; total_ms={total_ms}; used_rescue={used_rescue}\n"
        f"{formatted}"
    )


def _search_org_knowledge_impl(
    startup_done: threading.Event,
    org_id: str = "",
    query: str = "",
    scope_node_id: str | None = None,
    max_results: int = _FINAL_TOP_N,
) -> str:
    t_start = time.perf_counter()
    if not startup_done.is_set():
        return f"{MCP_LOADING_MESSAGE} Retry shortly."
    try:
        org_id = resolve_effective_org_id(org_id)
    except ValueError as exc:
        return f"[ERROR] {exc}"
    if deny := assert_mcp_org_scoped_credential(org_id):
        return deny
    if deny := assert_mcp_org_reader(org_id):
        return deny
    if len(query or "") > 4000:
        return "[ERROR] query must be at most 4000 characters."
    max_results = min(max(1, max_results), _FINAL_TOP_N)
    log.info(
        "search_org_knowledge org_id=%s query=%r max_results=%s",
        org_id,
        format_query_for_log(query),
        max_results,
    )
    filters = OrgQueryFilters()
    context_profile = ""
    try:
        with org_request_scope(org_id, scope_node_id=scope_node_id) as scope:
            context_profile = resolve_mcp_context_profile(scope.project_ids)
            where = build_chroma_where(filters, scope.org_id, scope.project_ids)
            payload = run_org_search(
                scope,
                query=query,
                max_results=max_results,
                where=where,
                include_low_confidence=True,
            )
    except OrgIsolationError as exc:
        return f"[ERROR] {exc}"
    except ValueError as exc:
        return f"[ERROR] {exc}"
    status = payload.get("status", "")
    message = payload.get("message") or ""
    results = payload.get("results") or []
    pmeta = payload.get("metadata") or {}
    confidence_threshold = pmeta.get("confidence_threshold", 0.45)
    confidence_margin = pmeta.get("confidence_margin", 0.05)
    used_rescue = pmeta.get("used_rescue", False)
    if status_error := _search_status_error(status, message):
        return status_error
    if not results:
        return _enforce_search_tool_output(_search_not_found_body(org_id, query), org_id=org_id)

    ranked = _search_hits_from_results(results)
    top_score = ranked[0].rerank_score if ranked else 0.0
    total_ms = round((time.perf_counter() - t_start) * 1000, 1)
    sources = [h.source for h in ranked]
    log_retrieval_event(
        tool="search_org_knowledge",
        query=query,
        status=status or "ok",
        result_count=len(ranked),
        sources=sources,
        top_score=top_score,
        extra={"org_id": org_id, "channel": "mcp"},
    )
    log.info("search_org_knowledge done in %.1fms â€” %s results (status=%s)", total_ms, len(ranked), status)

    from local_rag.prompt import resolve_prompt_config

    resolved = resolve_prompt_config(org_id=org_id)
    if status == "no_match":
        candidates = ranked[:_MCP_NO_MATCH_TOP_N]
        formatted = compile_xml_context(
            candidates,
            max_context_chars=150_000,
            profile_id=context_profile,
            collection_configs=resolved.collection_prompts,
        )
        body = _search_no_match_body(
            query=query,
            top_score=top_score,
            confidence_threshold=confidence_threshold,
            confidence_margin=confidence_margin,
            formatted=formatted,
        )
        return _enforce_search_tool_output(body, org_id=org_id)

    formatted = compile_xml_context(
        ranked,
        max_context_chars=150_000,
        profile_id=context_profile,
        collection_configs=resolved.collection_prompts,
    )
    body = _search_ok_body(
        org_id=org_id,
        query=query,
        ranked_count=len(ranked),
        status=status,
        top_score=top_score,
        confidence_threshold=confidence_threshold,
        confidence_margin=confidence_margin,
        total_ms=total_ms,
        used_rescue=used_rescue,
        formatted=formatted,
    )
    return _enforce_search_tool_output(body, org_id=org_id)


@mcp.tool()
def get_my_mcp_connection(org_id: str = "") -> str:
    """Return MCP HTTP connection details for the authenticated user."""
    return _get_my_mcp_connection_impl(_startup_done, org_id)


@mcp.tool()
def search_org_knowledge(
    org_id: str = "",
    query: str = "",
    scope_node_id: str | None = None,
    max_results: int = _FINAL_TOP_N,
) -> str:
    """Search an organization's knowledge base for passages relevant to a query.

    Uses hybrid retrieval (dense + BM25) with cross-encoder reranking.
    Call once per substantive question or information need.

    Multi-call expectation: for each question, call this tool 2â€“3 times with
    different query phrasings (synonyms, related terms, abbreviations vs full
    spellings) before concluding the KB has no detail.

    On no_match, up to 8 low-confidence candidate passages are included â€”
    read their content and judge relevance yourself before writing NOT_FOUND.

    org_id is optional when X-Org-Id is set on the MCP connection.

    Every response includes an MCP ENFORCEMENT block (grounding, human approval,
    low-score judgment, multi-pass search). Follow it before drafting.
    """
    return _search_org_knowledge_impl(_startup_done, org_id, query, scope_node_id, max_results)


@mcp.tool()
def get_org_knowledge_base_status(org_id: str = "") -> str:
    """Report indexed documents and DB health for one organization.

    org_id is optional when X-Org-Id is set on the MCP connection.
    """
    if not _startup_done.is_set():
        return MCP_LOADING_MESSAGE
    try:
        org_id = resolve_effective_org_id(org_id)
    except ValueError as exc:
        return f"[ERROR] {exc}"
    if deny := assert_mcp_org_scoped_credential(org_id):
        return deny
    if deny := assert_mcp_org_reader(org_id):
        return deny
    from local_rag.org_registry import get_org_registry

    if get_org_registry().is_org_stopped(org_id):
        return (
            f"[ORG_STOPPED] Organization {org_id!r} is stopped. "
            "Start the organization from the dashboard before checking status."
        )
    manifest = load_workspace(create_if_missing=False)
    record = manifest.organization_by_id(org_id) if manifest else None
    display_name = record.display_name if record else org_id
    try:
        with org_request_scope(org_id, warm=True):
            kb = read_org_kb_status(org_id)
        if not kb.ready:
            return f"[ERROR] {kb.message}"
        header = "[OK] Knowledge Base is Ready" if kb.chunk_count else "[EMPTY] Ready, no chunks"
        collection_name = kb.collection_name or "(per-project collections)"
        db_path = org_vector_db_path(org_id)
        lines = [
            header,
            f"   Display name       : {display_name}",
            f"   Organization       : {org_id}",
            f"   Indexed chunks     : {kb.chunk_count}",
            f"   Unique documents   : {len(kb.source_files)}",
            f"   Embedding model    : {kb.embedding_model}",
            f"   Collection         : {collection_name}",
            "",
            "Indexed Documents:",
        ]
        lines.extend(f"   * {src}" for src in kb.source_files)
        lines.append(f"\n   DB path  : {db_path}")
        from local_rag.db.audit import audit_log

        audit_log(action="mcp_status_check", org_id=org_id, resource_type="knowledge_base")
        return "\n".join(lines)
    except ValueError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        log.exception("get_org_knowledge_base_status failed org_id=%s", org_id)
        return f"[ERROR] {exc}"




def run() -> None:
    require_streamable_http_transport()
    _preload()
    app = mcp.streamable_http_app()
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(McpOrgHeaderMiddleware)
    app.add_middleware(McpRateLimitMiddleware)
    app.add_middleware(McpAuthMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(CorrelationIdMiddleware)
    import uvicorn

    uvicorn.run(
        app,
        host=mcp_host(),
        port=mcp_port(),
        log_level=os.getenv("MCP_LOG_LEVEL", "info").lower(),
    )

