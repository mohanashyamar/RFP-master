"""API singleton for in-process ProjectRegistry."""

from __future__ import annotations

from local_rag.logger import log
from local_rag.project_registry import ProjectRegistry, get_project_registry


def get_registry() -> ProjectRegistry:
    return get_project_registry()


def shutdown_project_registry() -> None:
    log.info("Project registry shutdown started")
    get_registry().shutdown_all()
    log.info("Project registry shutdown complete")
