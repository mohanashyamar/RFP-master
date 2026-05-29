"""Windows-safe subprocess helpers for ``app.py dev`` / ``start``."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI_DIR = ROOT / "ui"


def node_executable() -> str:
    """Return the Node.js executable name for the current platform."""
    return "node.exe" if sys.platform == "win32" else "node"


def subprocess_creationflags() -> int:
    """Isolate dev children from console Ctrl+C on Windows (uvicorn reload)."""
    if sys.platform == "win32":
        return subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    return 0


def dev_popen(
    args: list[str],
    *,
    cwd: Path | str,
    env: dict[str, str] | None = None,
) -> subprocess.Popen:
    """Spawn a dev child with stdout piped and an isolated process group on Windows."""
    kwargs: dict = {
        "args": args,
        "cwd": str(cwd),
        "env": env if env is not None else os.environ.copy(),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
    }
    flags = subprocess_creationflags()
    if flags:
        kwargs["creationflags"] = flags
    return subprocess.Popen(**kwargs)


def vite_script_argv(*, port: int) -> list[str]:
    """Launch Vite directly (avoids npm.cmd batch-job prompts on Windows)."""
    vite_js = UI_DIR / "node_modules" / "vite" / "bin" / "vite.js"
    return [node_executable(), str(vite_js), "--port", str(port)]
