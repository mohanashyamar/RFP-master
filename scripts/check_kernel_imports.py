#!/usr/bin/env python3
"""Fail CI when known-removed kernel symbols are imported from wrong modules."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = (ROOT / "src" / "local_rag", ROOT / "api")
SKIP_SUFFIXES = ("/__pycache__/",)

BANNED = (
    (re.compile(r"\bfrom\s+local_rag\.index\.embedding_functions\s+import\s+[^\n]*ChromaEmbeddingFunction"), "ChromaEmbeddingFunction was removed from embedding_functions"),
    (re.compile(r"\bimport\s+local_rag\.runtime_profiles\b"), "runtime_profiles module was removed"),
    (re.compile(r"\bfrom\s+local_rag\.org\.storage\s+import\s+[^\n]*org_collection_legacy_candidates"), "import org_collection_legacy_candidates from local_rag.org.chroma_migrate"),
    (re.compile(r"\bfrom\s+api\.routes\s+import\s+ingest\b"), "legacy api.routes.ingest was removed; use project_ingest"),
    (re.compile(r"\bfrom\s+api\.routes\.ingest\s+import\b"), "legacy api.routes.ingest was removed; use project_ingest"),
)


def _scan_python_file(path: Path, violations: list[str]) -> None:
    text = path.read_text(encoding="utf-8")
    rel = path.relative_to(ROOT)
    for pattern, message in BANNED:
        if pattern.search(text):
            violations.append(f"{rel}: {message}")


def _iter_python_sources():
    for base in SCAN_DIRS:
        if not base.is_dir():
            continue
        for path in base.rglob("*.py"):
            if any(s in str(path) for s in SKIP_SUFFIXES):
                continue
            yield path


def main() -> int:
    violations: list[str] = []
    for path in _iter_python_sources():
        _scan_python_file(path, violations)
    if violations:
        for line in violations:
            print(line, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
