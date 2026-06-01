"""scripts/sync_env.py merges defaults into .env without overwriting."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_SYNC = _REPO / "scripts" / "sync_env.py"


def _run_sync_env(*args: str, env_file: Path) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(_SYNC), *args, "--env-file", str(env_file)]
    return subprocess.run(cmd, cwd=_REPO, capture_output=True, text=True, check=False)


def test_merge_missing_does_not_overwrite(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("POSTGRES_USER=custom\nLOCAL_RAG_DEV_MODE=0\n", encoding="utf-8")
    result = _run_sync_env("--profile", "dev", "--merge-missing", env_file=target)
    assert result.returncode == 0, result.stderr
    text = target.read_text(encoding="utf-8")
    assert "POSTGRES_USER=custom" in text
    assert "POSTGRES_PASSWORD=" in text
    assert "DATABASE_URL=" in text


def test_merge_missing_adds_postgres_keys(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("# empty\n", encoding="utf-8")
    result = _run_sync_env("--profile", "dev", "--merge-missing", "--create", env_file=target)
    assert result.returncode == 0, result.stderr
    text = target.read_text(encoding="utf-8")
    for key in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "DATABASE_URL"):
        assert f"{key}=" in text


def test_check_fails_when_postgres_missing(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("LOCAL_RAG_DEV_MODE=1\n", encoding="utf-8")
    result = _run_sync_env("--profile", "dev", "--check", env_file=target)
    assert result.returncode == 1


def test_defaults_manifest_has_no_model_ids() -> None:
    path = _REPO / "env" / "compose.defaults.env"
    forbidden = (
        "EMBEDDING_MODEL=",
        "RERANKER_MODEL=",
        "MODEL_SERVER_BGE_URL=",
        "MODEL_SERVER_JINA_URL=",
    )
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        for prefix in forbidden:
            assert not stripped.startswith(prefix), stripped
