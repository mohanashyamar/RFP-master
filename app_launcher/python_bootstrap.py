"""Re-exec ``app.py`` into the project virtualenv when present."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def resolve_project_python() -> Path | None:
    """Return the project venv interpreter, or None if no venv exists."""
    for venv in (".venv", "venv"):
        for scripts_bin in ("Scripts", "bin"):
            for exe in ("python.exe", "python"):
                candidate = ROOT / venv / scripts_bin / exe
                if candidate.is_file():
                    return candidate.resolve()
    return None


def _is_setup_without_venv(argv: list[str]) -> bool:
    if len(argv) < 2 or argv[1] != "setup":
        return False
    return resolve_project_python() is None


def _should_skip_reexec() -> bool:
    if os.environ.get("LOCAL_RAG_SKIP_VENV_REEXEC") == "1":
        return True
    argv0 = Path(sys.argv[0]).name.lower() if sys.argv else ""
    return "pytest" in argv0


def ensure_project_interpreter(argv: list[str] | None = None) -> None:
    """
    Re-run this process with the project ``.venv`` Python when it exists.

    Skipped when creating a new venv via ``app.py setup``, under pytest, or when
  ``LOCAL_RAG_SKIP_VENV_REEXEC=1``.
    """
    if _should_skip_reexec():
        return
    argv = list(sys.argv if argv is None else argv)
    if _is_setup_without_venv(argv):
        return
    project_python = resolve_project_python()
    if project_python is None:
        if len(argv) >= 2 and argv[1] == "setup":
            return
        sys.stderr.write(
            "No project virtualenv (.venv or venv). Run: python app.py setup\n"
        )
        raise SystemExit(1)
    if Path(sys.executable).resolve() == project_python:
        return
    os.execv(str(project_python), [str(project_python), *argv])


def describe_project_python() -> str | None:
    """Human-readable interpreter line for startup banners."""
    project_python = resolve_project_python()
    if project_python is None:
        return None
    probe = subprocess.run(
        [str(project_python), "-c", "import sys; print(sys.version.split()[0])"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    version = probe.stdout.strip() if probe.returncode == 0 else "?"
    return f"{project_python} ({version})"
