"""Assert importing local_rag.config does not reload runtime or read active project."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def test_import_config_has_no_runtime_side_effects() -> None:
    script = """
import sys
from pathlib import Path
root = Path(sys.argv[1])
sys.path.insert(0, str(root / "src"))
import local_rag.config as cfg
assert not getattr(cfg, "_RUNTIME_BOOTSTRAPPED", False), (
    "config import must not call reload_runtime_config / apply_active_project"
)
"""
    proc = subprocess.run(
        [sys.executable, "-c", script, str(_ROOT)],
        capture_output=True,
        text=True,
        cwd=str(_ROOT),
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
