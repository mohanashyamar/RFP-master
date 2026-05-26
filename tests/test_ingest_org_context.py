"""Ingest org context resolution (project-scoped uploads without active org)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from local_rag.org.isolation import OrgIsolationError, require_org_for_ingest


def test_require_org_for_ingest_from_project_id() -> None:
    with patch(
        "local_rag.org.storage.resolve_project_org_context",
        return_value=("org-a", "node-1"),
    ), patch(
        "local_rag.org.isolation.load_workspace",
    ) as load_ws:
        load_ws.return_value.organization_by_id.return_value = object()
        assert require_org_for_ingest("lib-a") == "org-a"


def test_require_org_for_ingest_raises_without_project_or_active_org() -> None:
    with patch("local_rag.org.isolation.get_active_org_id", return_value=None), patch(
        "local_rag.org.storage.resolve_project_org_context",
        return_value=(None, None),
    ):
        with pytest.raises(OrgIsolationError, match="Organization context is required"):
            require_org_for_ingest(None)
