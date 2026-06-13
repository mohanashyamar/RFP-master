"""API singleton for OrgRegistry."""

from __future__ import annotations

from local_rag.logger import log
from local_rag.org_registry import get_org_registry


def get_org_registry_service():
    return get_org_registry()


def shutdown_org_registry() -> None:
    log.info("Org registry shutdown started")
    get_org_registry().shutdown_all()
    log.info("Org registry shutdown complete")
