"""Launcher venv resolution (no re-exec in tests)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app_launcher.python_bootstrap import (
    _is_setup_without_venv,
    resolve_project_python,
)


def test_resolve_project_python_finds_venv() -> None:
    root = Path(__file__).resolve().parents[1]
    expected = root / ".venv" / ("Scripts" if sys.platform == "win32" else "bin") / (
        "python.exe" if sys.platform == "win32" else "python"
    )
    if not expected.is_file():
        pytest.skip("project .venv not present")
    resolved = resolve_project_python()
    assert resolved is not None
    assert resolved.resolve() == expected.resolve()


def test_setup_without_venv_skips_reexec_when_no_venv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app_launcher.python_bootstrap.resolve_project_python",
        lambda: None,
    )
    assert _is_setup_without_venv([str(Path("app.py")), "setup"]) is True
    assert _is_setup_without_venv([str(Path("app.py")), "dev"]) is False
