"""App scaffold placeholder substitution and apps/test export consistency."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.config import PROJECT_ROOT
from local_rag.project.app_scaffold import (
    APP_PLACEHOLDER,
    assert_scaffold_fully_substituted,
    substitute_app_placeholders,
)


def test_substitute_replaces_all_text_files(tmp_path: Path) -> None:
    app_root = tmp_path / "my_app"
    app_root.mkdir()
    (app_root / "config.py").write_text(
        f'APP_ID = "{APP_PLACEHOLDER}"\nCOLLECTION_NAME = f"{{APP_ID}}_kb"\n',
        encoding="utf-8",
    )
    (app_root / "mcp_server.py").write_text(
        f'mcp = create_mcp_server("{APP_PLACEHOLDER}")\n',
        encoding="utf-8",
    )
    substitute_app_placeholders(app_root, "my-app")
    assert_scaffold_fully_substituted(app_root)
    assert 'APP_ID = "my_app"' in (app_root / "config.py").read_text(encoding="utf-8")
    assert 'create_mcp_server("my_app")' in (app_root / "mcp_server.py").read_text(encoding="utf-8")


def test_assert_scaffold_fails_when_placeholder_remains(tmp_path: Path) -> None:
    app_root = tmp_path / "bad"
    app_root.mkdir()
    (app_root / "leftover.py").write_text(f'x = "{APP_PLACEHOLDER}"\n', encoding="utf-8")
    with pytest.raises(ValueError, match=APP_PLACEHOLDER):
        assert_scaffold_fully_substituted(app_root)


@pytest.mark.parametrize(
    "relative",
    [
        "apps/test/mcp_server.py",
        "apps/test/config.py",
        "apps/test/prompts/instructions.md",
    ],
)
def test_apps_test_matches_exported_scaffold(relative: str) -> None:
    path = PROJECT_ROOT / relative
    text = path.read_text(encoding="utf-8")
    assert APP_PLACEHOLDER not in text
    if relative.endswith("mcp_server.py"):
        assert "stdio MCP" in text or "deprecated" in text.lower()
        assert "sys.exit(1)" in text
    if relative.endswith("config.py"):
        assert 'APP_ID = "test"' in text
        assert 'COLLECTION_NAME = f"{APP_ID}_kb"' in text
