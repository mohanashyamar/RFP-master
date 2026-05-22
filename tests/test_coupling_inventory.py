"""Guard: api/routes must not reach vectorstore.db private attributes."""

from __future__ import annotations

import pytest
from pathlib import Path

_API_ROUTES = Path(__file__).resolve().parent.parent / "api" / "routes"
_FORBIDDEN = (
    "vectorstore.db._collection",
    "vectorstore.db._lock",
    "vectorstore.db._bm25_payload",
    "vectorstore.db._models_loaded",
    "vectorstore.db._bound_fingerprint",
    "vectorstore.db._source_files",
)


def test_api_routes_avoid_vectorstore_db_internals() -> None:
    violations: list[str] = []
    for path in sorted(_API_ROUTES.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for needle in _FORBIDDEN:
            if needle in text:
                violations.append(f"{path.name}: {needle}")
    assert not violations, "Use local_rag.index.operations / IngestPipeline:\n" + "\n".join(violations)
