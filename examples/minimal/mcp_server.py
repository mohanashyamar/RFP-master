"""Minimal neutral KB — copy to apps/<your-team>/ and customize prompts."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from local_rag.adapters.mcp import create_mcp_server
from local_rag.engine import RetrievalEngine
from local_rag.formatting.xml_delimited import XmlDelimitedFormatter
from local_rag.inference.hf_offline import configure_hf_offline

configure_hf_offline()
_engine = RetrievalEngine.from_env()
_formatter = XmlDelimitedFormatter(root_tag="reference_materials")


def search_knowledge(query: str, max_results: int = 8) -> str:
    if not _engine.is_ready() and not _engine.bootstrap():
        return "[ERROR] Engine not ready."
    outcome = _engine.search(query=query, max_results=min(max_results, 8))
    return _formatter.format(outcome.results)


mcp = create_mcp_server(
    "Minimal KB",
    instructions="Call search_knowledge before answering. Ground answers in retrieved text only.",
    tools=[search_knowledge],
)


if __name__ == "__main__":
    _engine.bootstrap()
    mcp.run()
