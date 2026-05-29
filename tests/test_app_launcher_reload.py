"""Dev launcher uvicorn reload scope (do not watch tests/ or UI)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app_launcher.runtime import (
    RESTART_ALL_CODE,
    RESTART_CODE,
    ROOT,
    api_reload_argv,
    handle_dead_process,
)
from app_launcher.subprocess_spawn import UI_DIR, subprocess_creationflags, vite_script_argv


def test_api_reload_argv_watches_app_code_only() -> None:
    argv = api_reload_argv(8000)
    assert "--reload" in argv
    api_dir = str(ROOT / "api")
    kernel_dir = str(ROOT / "src" / "local_rag")
    assert api_dir in argv
    assert kernel_dir in argv
    reload_dir_indices = [i for i, token in enumerate(argv) if token == "--reload-dir"]
    assert len(reload_dir_indices) == 2
    watched = {argv[i + 1] for i in reload_dir_indices}
    assert watched == {api_dir, kernel_dir}


def test_api_reload_argv_has_no_glob_exclude() -> None:
    """Uvicorn on Windows expands ``--reload-exclude`` globs into extra CLI args."""
    argv = api_reload_argv(8000)
    assert "--reload-exclude" not in argv


def test_subprocess_creationflags_on_windows() -> None:
    if sys.platform == "win32":
        assert subprocess_creationflags() == subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        assert subprocess_creationflags() == 0


def test_vite_script_argv_uses_node_directly() -> None:
    argv = vite_script_argv(port=3000)
    assert argv[-1] == "3000"
    assert argv[-2] == "--port"
    assert argv[0].startswith("node")
    assert str(UI_DIR / "node_modules" / "vite" / "bin" / "vite.js") in argv[1]


@patch("app_launcher.runtime._restart_api_process")
def test_handle_dead_process_restarts_api_on_uvicorn_reload_exit(mock_restart) -> None:
    new_proc = MagicMock()
    mock_restart.return_value = [("API", new_proc)]
    old_proc = MagicMock()
    old_proc.returncode = 1
    procs = [("API", old_proc), ("MCP", MagicMock())]
    updated, should_stop = handle_dead_process(
        "API",
        old_proc,
        procs,
        start_api=True,
        api_port=8000,
        api_uvicorn_reload=True,
    )
    assert should_stop is False
    assert updated == [("API", new_proc)]
    mock_restart.assert_called_once()


@patch("app_launcher.runtime._restart_api_process")
def test_handle_dead_process_honors_restart_code(mock_restart) -> None:
    mock_restart.return_value = [("API", MagicMock())]
    old_proc = MagicMock()
    old_proc.returncode = RESTART_CODE
    procs = [("API", old_proc)]
    _updated, should_stop = handle_dead_process(
        "API",
        old_proc,
        procs,
        start_api=True,
        api_port=8000,
        api_uvicorn_reload=False,
    )
    assert should_stop is False
    mock_restart.assert_called_once()


@patch("app_launcher.runtime._restart_api_and_mcp_processes")
def test_handle_dead_process_honors_restart_all_code(mock_restart_all) -> None:
    mock_restart_all.return_value = [("API", MagicMock()), ("MCP", MagicMock())]
    old_proc = MagicMock()
    old_proc.returncode = RESTART_ALL_CODE
    mcp_proc = MagicMock()
    procs = [("API", old_proc), ("MCP", mcp_proc)]
    _updated, should_stop = handle_dead_process(
        "API",
        old_proc,
        procs,
        start_api=True,
        api_port=8000,
        api_uvicorn_reload=False,
    )
    assert should_stop is False
    mock_restart_all.assert_called_once()
