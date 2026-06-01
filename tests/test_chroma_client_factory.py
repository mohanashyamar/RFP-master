"""Ensure Chroma clients are created only via chroma_client factory."""

from __future__ import annotations

import ast
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src" / "local_rag"
_API = _ROOT / "api"
_ALLOWED = {_SRC / "vectorstore" / "chroma_client.py"}
_PATTERN = re.compile(r"chromadb\.PersistentClient\s*\(")
_CHROMA_LOCAL_OK = "chroma-local-ok"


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


def _create_chroma_call_violations(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    if _CHROMA_LOCAL_OK in text:
        return []
    tree = ast.parse(text, filename=str(path))
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = None
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr
        if name != "create_chroma_client":
            continue
        keys = {kw.arg for kw in node.keywords if kw.arg}
        if "path" in keys and "tenant" not in keys:
            violations.append(f"{path.relative_to(_ROOT)}:{node.lineno}")
    return violations


def test_create_chroma_client_path_only_includes_tenant_or_marker() -> None:
    """Path-only create_chroma_client is allowed only in chroma_client.py (local mode)."""
    violations: list[str] = []
    for base in (_SRC, _API):
        for path in _iter_py_files(base):
            if path.resolve() in {p.resolve() for p in _ALLOWED}:
                continue
            violations.extend(_create_chroma_call_violations(path))
    assert not violations, (
        "create_chroma_client(path=...) without tenant= breaks RaaS; "
        "use open_chroma_for_index or pass tenant/database: "
        + ", ".join(violations)
    )
