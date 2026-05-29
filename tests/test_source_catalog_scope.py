"""Source catalog scope guard behavior."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from local_rag.org.isolation import OrgIsolationError
from local_rag.index.source_catalog import (
    _load_indexed_sources_from_vectorstore,
    project_indexed_sources,
)


def test_project_indexed_sources_returns_empty_when_org_unlinked(tmp_path: Path) -> None:
    with (
        patch("local_rag.project.loader.load_manifest", return_value=MagicMock(index={})),
        patch(
            "local_rag.org.storage.resolve_vector_index_for_project",
            side_effect=OrgIsolationError("unlinked"),
        ),
    ):
        sources, hashes = project_indexed_sources("proj-a")
    assert sources == {}
    assert hashes == set()


def test_load_indexed_sources_from_vectorstore_requires_scoped_snapshot() -> None:
    with (
        patch("local_rag.vectorstore.is_ready", return_value=True),
        patch("local_rag.runtime_config.snapshot.get_scoped_request_snapshot", return_value=None),
    ):
        sources, hashes = _load_indexed_sources_from_vectorstore()
    assert sources == {}
    assert hashes == set()
