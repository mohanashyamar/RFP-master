"""Path confinement helpers."""

from __future__ import annotations

import pytest
from pathlib import Path

from local_rag.security.paths import resolve_path_under_root, write_text_under_root


def test_resolve_path_under_root_allows_child(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    target = root / "credentials.json"
    assert resolve_path_under_root(target, root) == target.resolve()


def test_resolve_path_under_root_rejects_escape(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    with pytest.raises(ValueError, match="escapes"):
        resolve_path_under_root(outside, root)


def test_write_text_under_root(tmp_path: Path) -> None:
    root = tmp_path / "models"
    root.mkdir()
    target = root / "registry.json"
    write_text_under_root(target, root, '{"ok": true}')
    assert target.read_text(encoding="utf-8") == '{"ok": true}'
