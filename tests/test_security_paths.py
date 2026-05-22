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
    write_text_under_root(root, "registry.json", '{"ok": true}')
    assert (root / "registry.json").read_text(encoding="utf-8") == '{"ok": true}'


def test_write_text_under_root_rejects_unknown_name(tmp_path: Path) -> None:
    root = tmp_path / "models"
    root.mkdir()
    with pytest.raises(ValueError, match="not allowlisted"):
        write_text_under_root(root, "unknown.json", "{}")


def test_write_text_under_root_rejects_traversal(tmp_path: Path) -> None:
    root = tmp_path / "models"
    root.mkdir()
    with pytest.raises(ValueError, match="Invalid relative path"):
        write_text_under_root(root, "../escape.json", "{}")


def test_write_text_under_root_rejects_nested_path(tmp_path: Path) -> None:
    root = tmp_path / "models"
    root.mkdir()
    with pytest.raises(ValueError, match="Invalid relative path"):
        write_text_under_root(root, "nested/file.json", "{}")
