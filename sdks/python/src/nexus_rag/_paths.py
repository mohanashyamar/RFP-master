"""URL path helpers for the Nexus RAG API."""

from __future__ import annotations

from urllib.parse import quote


def q(value: str) -> str:
    return quote(str(value), safe="")


def project(project_id: str, suffix: str = "") -> str:
    return f"/api/projects/{q(project_id)}{suffix}"


def org(org_id: str, suffix: str = "") -> str:
    return f"/api/organizations/{q(org_id)}{suffix}"
