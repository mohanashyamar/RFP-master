"""Process-pool worker entry points with propagated RAG config."""

from __future__ import annotations

from typing import Any

from local_rag.ingest.chunking import parse_file_chunks_with_quarantine


def init_worker_config(config_dict: dict[str, Any] | None) -> None:
    """Set active RAG config in a child process before parsing."""
    if not config_dict:
        return
    import os

    from local_rag.core.config_builder import config_from_worker_dict

    org_env = config_dict.get("org_env") or {}
    if isinstance(org_env, dict):
        for key, value in org_env.items():
            if value is not None and str(key) not in os.environ:
                os.environ[str(key)] = str(value)
    org_id = config_dict.get("org_id")
    if org_id:
        from local_rag.org.context import set_active_org_id

        set_active_org_id(str(org_id))
    project_id = config_dict.get("project_id")
    if project_id:
        from local_rag.project.context import set_active_project_id

        set_active_project_id(str(project_id))
    config_from_worker_dict(config_dict)


def parse_file_in_worker(
    filepath_str: str,
    *,
    ingest_source: str = "api:ingest",
) -> tuple[list[dict], int, int]:
    """Parse one file using config initialized via ``init_worker_config``."""
    return parse_file_chunks_with_quarantine(filepath_str, ingest_source=ingest_source)
