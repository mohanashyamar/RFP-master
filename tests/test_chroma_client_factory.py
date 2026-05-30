"""Ensure Chroma clients are created only via chroma_client factory."""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src" / "local_rag"
_API = _ROOT / "api"
_ALLOWED = {_SRC / "vectorstore" / "chroma_client.py"}
_PATTERN = re.compile(r"chromadb\.PersistentClient\s*\(")


def _iter_py_files(base: Path) -> list[Path]:
    if not base.is_dir():
        return []
    return [p for p in base.rglob("*.py") if p.is_file()]


def test_no_direct_persistent_client_outside_factory() -> None:
    violations: list[str] = []
    for base in (_SRC, _API):
        for path in _iter_py_files(base):
            if path.resolve() in {p.resolve() for p in _ALLOWED}:
                continue
            text = path.read_text(encoding="utf-8")
            if _PATTERN.search(text):
                violations.append(str(path.relative_to(_ROOT)))
    assert not violations, (
        "Use create_chroma_client() instead of chromadb.PersistentClient(): "
        + ", ".join(violations)
    )
