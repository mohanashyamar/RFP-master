"""MCP entrypoint for test — minimal exported app for projects/test (see export_to_app)."""

from __future__ import annotations

import sys
from pathlib import Path

APP_ID = "test"

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from local_rag.adapters.mcp import create_mcp_server
from local_rag.engine import RetrievalEngine
from local_rag.inference.hf_offline import configure_hf_offline

configure_hf_offline()
_engine = RetrievalEngine.from_env()
_PROMPTS = Path(__file__).parent / "prompts" / "instructions.md"
_INSTRUCTIONS = _PROMPTS.read_text(encoding="utf-8") if _PROMPTS.exists() else "Search the knowledge base before answering."


def search_knowledge(query: str, max_results: int = 8) -> str:
    """Search the local knowledge base."""
    if not _engine.is_ready() and not _engine.bootstrap():
        return "[ERROR] Engine not ready."
    outcome = _engine.search(query=query, max_results=min(max_results, 8))
    if not outcome.results:
        return "[NOT_FOUND] No relevant passages."
    return _engine.format_context(outcome.results)


mcp = create_mcp_server(APP_ID, instructions=_INSTRUCTIONS, tools=[search_knowledge])


if __name__ == "__main__":
    if not _engine.is_ready() and not _engine.bootstrap():
        sys.exit(1)
    mcp.run()
