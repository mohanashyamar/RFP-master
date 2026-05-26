"""API singleton for OrgRegistry."""

from __future__ import annotations

from local_rag.org_registry import get_org_registry


def get_org_registry_service():
    return get_org_registry()


def shutdown_org_registry() -> None:
    get_org_registry().shutdown_all()
