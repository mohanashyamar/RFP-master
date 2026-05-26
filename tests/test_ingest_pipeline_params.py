"""IngestPipeline passes parameters without env cross-talk."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from local_rag.ingest.pipeline import IngestPipeline
from local_rag.ingest.types import IngestResult


def test_pipeline_calls_build_database_with_paths(tmp_path: Path) -> None:
    file_a = tmp_path / "a.txt"
    file_b = tmp_path / "b.txt"
    file_a.write_text("hello", encoding="utf-8")
    file_b.write_text("world", encoding="utf-8")
    expected = IngestResult(added=1, deleted=0, unchanged=0, errors=[], elapsed_ms=1.0)

    with patch("local_rag.org.isolation.require_org_id"):
        with patch("local_rag.ingest.build_db.build_database", return_value=expected) as mocked:
            result = IngestPipeline().run(
                [file_a, file_b],
                clean_first=True,
                formats=["txt"],
            )
    assert result == expected
    mocked.assert_called_once()
    args, kwargs = mocked.call_args
    assert len(args[0]) == 2
    assert kwargs["clean_first"] is True
    assert kwargs["formats"] == ["txt"]
