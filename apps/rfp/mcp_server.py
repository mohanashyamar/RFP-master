"""
RFP reference MCP server — domain tools and prompts only; retrieval in local_rag.
"""

from __future__ import annotations

import os
import sys
import time
import threading
from pathlib import Path

import apps.rfp  # noqa: F401 — registers synonym variants
from apps.rfp import config as rfp_config
from local_rag import config, reranker, vectorstore
from local_rag.engine import RetrievalEngine
from local_rag.formatters import compile_xml_context
from local_rag.inference.hf_offline import configure_hf_offline
from local_rag.inference.mcp_security import assert_mcp_local_inference_stack
from local_rag.logger import log
from local_rag.retrieval_audit import log_retrieval_event
from local_rag.security.log_policy import format_query_for_log
from mcp.server.fastmcp import FastMCP

_APP_DIR = Path(__file__).resolve().parent
_INSTRUCTIONS = (_APP_DIR / "prompts" / "mcp_instructions.md").read_text(encoding="utf-8")

configure_hf_offline()

FINAL_TOP_N = 10
MCP_NO_MATCH_DEBUG_TOP_N = 3

mcp = FastMCP(rfp_config.MCP_SERVER_NAME, instructions=_INSTRUCTIONS)
_engine = RetrievalEngine.from_env()
_startup_done = threading.Event()


def _preload_models() -> None:
    from local_rag.org.mcp_bootstrap import enforce_mcp_org_binding
    from local_rag.runtime.bootstrap import bootstrap_runtime

    org_id = enforce_mcp_org_binding()
    project_id = (os.environ.get("PROJECT_ID") or "").strip()
    if not project_id:
        from local_rag.project.context import get_active_project_id
        project_id = get_active_project_id() or ""
    if project_id:
        from local_rag.project.context import set_active_project_id
        set_active_project_id(project_id)
    from local_rag.org.mcp_bootstrap import log_mcp_index_hint
    log_mcp_index_hint(org_id, project_id or None)
    bootstrap_runtime(apply_active_project=True)
    assert_mcp_local_inference_stack()
    log.info("=" * 50)
    log.info("RFP MCP Server starting up")
    from local_rag.project.context import get_active_project_id
    active_id = get_active_project_id()
    log.info(f"  Active project : {active_id or '(none — root .env)'}")
    if org_id:
        log.info(f"  Organization   : {org_id}")
    log.info(f"  DB path        : {config.active_vector_db_path()}")
    log.info(f"  Collection     : {config.active_collection_name()}")
    log.info(f"  Embedding      : {config.EMBEDDING_MODEL}")
    log.info("=" * 50)
    if not _engine.bootstrap():
        log.error(
            "MCP server will not start: embedding or reranker preload failed, "
            "or the vector store is not ready."
        )
        sys.exit(1)
    log.info("All models loaded. Waiting for Claude Desktop to connect.")
    _startup_done.set()


def _format_no_match_response(query: str, ranked: list, top_score: float) -> str:
    threshold = config.RETRIEVAL_CONFIDENCE_THRESHOLD
    margin = config.RETRIEVAL_CONFIDENCE_MARGIN
    header = (
        f"[NOT_FOUND — LOW CONFIDENCE CANDIDATES] Automated gate did not pass for: '{query}'\n"
        f"Top relevance score: {top_score:.3f} (threshold: {threshold:.3f}; margin rescue: ≥{margin:.3f} above #2)\n"
        "INSTRUCTION: Read each <document> below and decide from the TEXT whether it answers the question."
    )
    log.info(
        f"  SEARCH [NOT_FOUND] score={top_score:.3f} threshold={threshold} "
        f"debug_candidates={min(len(ranked), MCP_NO_MATCH_DEBUG_TOP_N)} "
        f"query={format_query_for_log(query)!r}"
    )
    if not ranked:
        return (
            f"[NOT_FOUND] The knowledge base does NOT contain a sufficiently relevant answer for: '{query}'\n"
            f"Top relevance score: {top_score:.3f} (minimum required: {threshold:.3f})\n"
            "MANDATORY INSTRUCTION: Write exactly 'Information not found in knowledge base.'"
        )
    debug = ranked[:MCP_NO_MATCH_DEBUG_TOP_N]
    formatted = compile_xml_context(debug)
    return f"{header}\n\nCandidate passages:\n{formatted}"


@mcp.tool()
def search_rfp_knowledge(query: str, max_results: int = FINAL_TOP_N) -> str:
    """Search the local RFP knowledge base (hybrid dense + BM25 + rerank)."""
    t_start = time.perf_counter()
    log.info(f"SEARCH called | query={format_query_for_log(query)!r} | max_results={max_results}")
    max_results = min(max_results, 8)
    if not _startup_done.is_set():
        peek = vectorstore.peek_kb_disk_summary()
        return (
            "[LOADING] Models still loading. Retry shortly.\n"
            f"[DISK] Indexed chunks: {peek.chunk_count}"
        )
    vectorstore.sync_vectorstore_if_kb_rebuilt_externally()
    if not _engine.is_ready():
        return "[ERROR] Models failed to load. Check logs/app.log."
    if vectorstore.status().chunk_count == 0:
        return "[WARNING] Knowledge base is empty. Run ingest first."
    outcome = _engine.search(query=query, max_results=max_results)
    ranked = outcome.results
    sources = [getattr(r, "source", "Unknown") for r in ranked]
    if outcome.status == "retrieval_error":
        log_retrieval_event(
            tool="search_rfp_knowledge", query=query, status=outcome.status,
            result_count=0, sources=[], extra={"message": outcome.message or ""},
        )
        return f"[RETRIEVAL_ERROR] {outcome.message}"
    if outcome.status == "no_match":
        log_retrieval_event(
            tool="search_rfp_knowledge", query=query, status=outcome.status,
            result_count=len(ranked), sources=sources, top_score=outcome.metadata.top_score,
        )
        return _format_no_match_response(query, ranked, outcome.metadata.top_score)
    formatted_context = _engine.format_context(ranked)
    log_retrieval_event(
        tool="search_rfp_knowledge", query=query, status=outcome.status,
        result_count=len(ranked), sources=sources, top_score=outcome.metadata.top_score,
        extra={"used_rescue": outcome.metadata.used_rescue, "total_ms": outcome.metadata.total_ms},
    )
    total = time.perf_counter() - t_start
    log.info(f"  SEARCH done in {total:.2f}s — {len(ranked)} results")
    return (
        f"Retrieved {len(ranked)} passage(s) for '{query}'\n"
        f"Status={outcome.status}; top_score={outcome.metadata.top_score:.3f}\n"
        f"{formatted_context}"
    )


@mcp.tool()
def reload_rfp_vectorstore_from_disk() -> str:
    """Reload Chroma + BM25 from disk (rare; normal ingest does not need this)."""
    if not _startup_done.is_set():
        return "[LOADING] Models still loading."
    from local_rag.index import operations as index_ops
    ok = index_ops.reload_store()
    if not ok or not vectorstore.is_ready():
        return "[ERROR] Reload failed."
    kb = vectorstore.status()
    return f"[OK] Chunks: {kb.chunk_count} | collection: {config.active_collection_name()}"


@mcp.tool()
def describe_knowledge_base() -> str:
    """Describe the content and scope of the knowledge base."""
    return get_knowledge_base_status()


@mcp.tool()
def get_knowledge_base_status() -> str:
    """Report indexed documents and DB health."""
    if not _startup_done.is_set():
        peek = vectorstore.peek_kb_disk_summary()
        return f"[LOADING] Disk chunks: {peek.chunk_count}"
    vectorstore.sync_vectorstore_if_kb_rebuilt_externally()
    kb = _engine.status()
    if not kb.ready:
        return f"[ERROR] {kb.message}"
    header = "[OK] Knowledge Base is Ready" if kb.chunk_count else "[EMPTY] Ready, no chunks"
    lines = [
        header,
        f"   Indexed chunks     : {kb.chunk_count}",
        f"   Unique documents   : {len(kb.source_files)}",
        f"   Embedding model    : {kb.embedding_model}",
        "",
        "Indexed Documents:",
    ]
    lines.extend(f"   * {src}" for src in kb.source_files)
    lines.append(f"\n   DB path  : {kb.db_path}")
    return "\n".join(lines)


def run() -> None:
    _preload_models()
    mcp.run()


if __name__ == "__main__":
    run()
