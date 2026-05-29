"""Ingest org context resolution (project-scoped uploads without active org)."""

from __future__ import annotations

from pathlib import Path
from contextlib import nullcontext
from unittest.mock import patch

import pytest

from api.ingest_runtime import _run_pipeline_sync
from local_rag.org.context import get_active_org_id, reset_active_org_id, set_active_org_id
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


def test_run_pipeline_sync_restores_previous_org_context() -> None:
    class FakeManifest:
        def to_dict(self) -> dict[str, str]:
            return {"project_id": "lib-a"}

    class FakePipeline:
        def run(self, *_args, **_kwargs):
            return "ok"

    token = set_active_org_id("org-a")
    try:
        with (
            patch("local_rag.org.storage.resolve_project_org_context", return_value=("org-b", "node-1")),
            patch("local_rag.project.loader.load_manifest", return_value=FakeManifest()),
            patch("local_rag.runtime_config.snapshot.RuntimeSnapshot.from_manifest", return_value=object()),
            patch("local_rag.core.context.RAGContext.for_snapshot", return_value=object()),
            patch("local_rag.project_scope.project_runtime_scope", return_value=nullcontext()),
            patch("local_rag.ingest.pipeline.IngestPipeline.from_context", return_value=FakePipeline()),
        ):
            result = _run_pipeline_sync(
                project_id="lib-a",
                staged_paths=[],
                clean_first=False,
                formats=None,
            )
        assert result == "ok"
        assert get_active_org_id() == "org-a"
    finally:
        reset_active_org_id(token)
