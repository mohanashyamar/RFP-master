"""Process-pool worker entry points with propagated RAG config."""

from __future__ import annotations

from typing import Any

from local_rag.ingest.chunking import parse_file_chunks_with_quarantine


def init_worker_config(config_dict: dict[str, Any] | None) -> None:
    """Set active RAG config in a child process before parsing."""
    if not config_dict:
        return
    from local_rag.core.config_builder import config_from_worker_dict

    config_from_worker_dict(config_dict)


def parse_file_in_worker(filepath_str: str) -> tuple[list[dict], int]:
    """Parse one file using config initialized via ``init_worker_config``."""
    return parse_file_chunks_with_quarantine(filepath_str)
