"""Multi-tenant MCP gateway (streamable HTTP only)."""

from __future__ import annotations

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
from local_rag.org.kb_status import read_org_kb_status
from local_rag.org.request_scope import org_request_scope, resolve_effective_org_id
from local_rag.org.storage import org_vector_db_path
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.org import list_organizations
from services.mcp_gateway.org_header import McpOrgHeaderMiddleware
from local_rag.retrieval_audit import log_retrieval_event
from local_rag.security.log_policy import format_query_for_log
from services.mcp_gateway.auth import McpApiKeyMiddleware
from services.mcp_gateway.config import mcp_host, mcp_port, require_streamable_http_transport

_ROOT = Path(__file__).resolve().parents[2]
_INSTRUCTIONS_PATH = _ROOT / "apps" / "rfp" / "prompts" / "mcp_instructions.md"
_TOOL_ENFORCEMENT_PATH = _ROOT / "apps" / "rfp" / "prompts" / "mcp_tool_enforcement.md"
_FINAL_TOP_N = 15
_MCP_NO_MATCH_TOP_N = 8
_startup_done = threading.Event()
_rag_app: RAGApp | None = None


def _org_directory_section() -> str:
    try:
        manifest = load_workspace(create_if_missing=False)
        if manifest is None or not manifest.organizations:
            return ""
        lines = [
            "\n\n## WORKSPACE ORGANIZATIONS",
            "Per-org Cursor MCP connections send `X-Org-Id` so tools may omit `org_id`.",
            "",
        ]
        for record in manifest.organizations:
            lines.append(f"- **{record.display_name}** (`{record.id}`)")
        return "\n".join(lines)
    except Exception:
        return ""


def _load_instructions() -> str:
    text = _INSTRUCTIONS_PATH.read_text(encoding="utf-8")
    return (
        text
        + "\n\n## MULTI-TENANT\n"
        "Pass `org_id` on each tool call, or set `X-Org-Id` on the MCP HTTP connection "
        "(per-organization Cursor entries). Explicit `org_id` wins over the header.\n"
        + _org_directory_section()
    )


_tool_enforcement_cache: str | None = None


def _load_tool_enforcement() -> str:
    """Per-call rules prepended to every search_org_knowledge result."""
    global _tool_enforcement_cache
    if _tool_enforcement_cache is None:
        _tool_enforcement_cache = _TOOL_ENFORCEMENT_PATH.read_text(encoding="utf-8").strip()
    return _tool_enforcement_cache


def _enforce_search_tool_output(body: str) -> str:
    """Wrap retrieval payload so Claude sees mandatory rules on every tool access."""
    return f"{_load_tool_enforcement()}\n\n---\n\n{body}"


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
        log.info("MCP gateway ready (thin proxy — search delegated to API).")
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


@mcp.custom_route("/health", methods=["GET"], include_in_schema=False)
async def health(_request: Request) -> PlainTextResponse:
    ready = _startup_done.is_set()
    return PlainTextResponse("ok" if ready else "starting", status_code=200 if ready else 503)


@mcp.tool()
def list_workspace_organizations() -> str:
    """List workspace organizations (org_id and display_name) for MCP client setup."""
    if not _startup_done.is_set():
        return "[LOADING] MCP gateway is still starting."
    try:
        from local_rag.security.api_key_registry import get_request_api_key_scope

        records = list_organizations()
        scope = get_request_api_key_scope()
        if scope is not None and "*" not in scope:
            records = [r for r in records if r.id in scope]
    except Exception as exc:
        return f"[ERROR] {exc}"
    if not records:
        return "[EMPTY] No organizations in workspace."
    lines = ["Organizations:", ""]
    for record in records:
        lines.append(f"- {record.display_name} (org_id={record.id})")
    return "\n".join(lines)


@mcp.tool()
def search_org_knowledge(
    org_id: str = "",
    query: str = "",
    scope_node_id: str | None = None,
    max_results: int = _FINAL_TOP_N,
) -> str:
    """Search an organization's knowledge base for passages relevant to a query.

    Uses hybrid retrieval (dense + BM25) with cross-encoder reranking.
    Call this for EACH question or section in the RFP — one call per question.

    Multi-call expectation: for each substantive question, call this tool 2–3 times
    with clearly different query phrasings (synonyms, process vs product terms,
    abbreviations vs full spellings) before concluding the KB has no detail.
    One narrow query is rarely sufficient.

    On no_match, up to 8 low-confidence candidate passages are included —
    read their content and judge relevance yourself before writing NOT_FOUND.

    org_id is optional when X-Org-Id is set on the MCP connection.

    Every response includes an MCP ENFORCEMENT block (grounding, human approval,
  low-score judgment, multi-pass search, one-sheet Excel order). Follow it before drafting.
    """
    t_start = time.perf_counter()
    if not _startup_done.is_set():
        return "[LOADING] MCP gateway is still starting. Retry shortly."
    try:
        org_id = resolve_effective_org_id(org_id)
    except ValueError as exc:
        return f"[ERROR] {exc}"
    max_results = min(max(1, max_results), _FINAL_TOP_N)
    log.info(
        "search_org_knowledge org_id=%s query=%r max_results=%s",
        org_id,
        format_query_for_log(query),
        max_results,
    )
    filters = OrgQueryFilters()
    try:
        with org_request_scope(org_id, scope_node_id=scope_node_id) as scope:
            where = build_chroma_where(filters, scope.org_id, scope.project_ids)
            payload = run_org_search(
                scope,
                query=query,
                max_results=max_results,
                where=where,
            )
    except ValueError as exc:
        return f"[ERROR] {exc}"
    status = payload.get("status", "")
    message = payload.get("message") or ""
    results = payload.get("results") or []
    pmeta = payload.get("metadata") or {}
    confidence_threshold = pmeta.get("confidence_threshold", 0.45)
    confidence_margin = pmeta.get("confidence_margin", 0.05)
    used_rescue = pmeta.get("used_rescue", False)
    if status in {
        "scope_not_found",
        "empty_scope",
        "kb_not_ready",
        "empty_kb",
        "retrieval_error",
        "org_stopped",
    }:
        return f"[{status.upper()}] {message}"
    if not results:
        return _enforce_search_tool_output(
            f"[NOT_FOUND] No passages for org_id={org_id!r} query={query!r}\n"
            "Write exactly: Information not found in knowledge base.\n"
            "Run 2–3 more searches with different queries before accepting NOT_FOUND."
        )

    class _Hit:
        def __init__(self, row: dict[str, Any]) -> None:
            self.document = row.get("document") or ""
            self.source = row.get("source") or "Unknown"
            self.rerank_score = float(row.get("score") or 0.0)

    ranked = [_Hit(row) for row in results]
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
        extra={"org_id": org_id},
    )
    log.info("search_org_knowledge done in %.1fms — %s results (status=%s)", total_ms, len(ranked), status)

    if status == "no_match":
        candidates = ranked[:_MCP_NO_MATCH_TOP_N]
        formatted = compile_xml_context(candidates, max_context_chars=150_000)
        header = (
            f"[NOT_FOUND — LOW CONFIDENCE CANDIDATES] Automated gate did not pass for query={query!r}\n"
            f"top_score={top_score:.3f}; confidence_threshold={confidence_threshold:.3f}; "
            f"confidence_margin={confidence_margin:.3f}\n"
            "If passages below accurately answer the question: draft from them only; "
            "append [HUMAN APPROVAL REQUIRED — KB-backed answer; low confidence score]. "
            "Do NOT add facts from pre-training. "
            "Use 'Information not found in knowledge base.' only if clearly off-topic after extra searches."
        )
        body = (
            f"{header}\n\nCandidate passages (below automated threshold — judge relevance from content):\n"
            f"{formatted}"
        )
        return _enforce_search_tool_output(body)

    formatted = compile_xml_context(ranked, max_context_chars=150_000)
    body = (
        f"Retrieved {len(ranked)} passage(s) for org_id={org_id!r} query={query!r}\n"
        f"Status={status}; top_score={top_score:.3f}; confidence_threshold={confidence_threshold:.3f}; "
        f"confidence_margin={confidence_margin:.3f}; total_ms={total_ms}; used_rescue={used_rescue}\n"
        f"{formatted}"
    )
    return _enforce_search_tool_output(body)


@mcp.tool()
def get_org_knowledge_base_status(org_id: str = "") -> str:
    """Report indexed documents and DB health for one organization.

    org_id is optional when X-Org-Id is set on the MCP connection.
    """
    if not _startup_done.is_set():
        return "[LOADING] MCP gateway is still starting."
    try:
        org_id = resolve_effective_org_id(org_id)
    except ValueError as exc:
        return f"[ERROR] {exc}"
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
    app.add_middleware(McpOrgHeaderMiddleware)
    app.add_middleware(McpApiKeyMiddleware)
    import uvicorn

    uvicorn.run(
        app,
        host=mcp_host(),
        port=mcp_port(),
        log_level=os.getenv("MCP_LOG_LEVEL", "info").lower(),
    )
