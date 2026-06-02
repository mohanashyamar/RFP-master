"""Cold test-search must enter manifest + runtime snapshot scope."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from api.models import SearchRequest
from api.services.project_search import run_test_search


def test_run_test_search_uses_project_runtime_scope() -> None:
    manifest = MagicMock()
    manifest.project_id = "test"
    manifest.index = {}
    snapshot = MagicMock()
    req = SearchRequest(query="hello", max_results=5)
    with (
        patch("api.services.project_search.load_manifest", return_value=manifest),
        patch("api.services.project_search.RuntimeSnapshot.from_manifest", return_value=snapshot),
        patch("api.services.project_search.project_runtime_scope") as scope,
        patch("api.services.project_search.core_config.reload_runtime_config"),
        patch("api.services.project_search.vectorstore.is_ready", return_value=False),
    ):
        scope.return_value.__enter__ = MagicMock(return_value=snapshot)
        scope.return_value.__exit__ = MagicMock(return_value=False)
        with pytest.raises(HTTPException) as exc:
            run_test_search("test", req)
    assert exc.value.status_code == 503
    scope.assert_called_once_with(manifest, snapshot)
