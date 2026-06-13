"""scripts/sync_env.py merges defaults into .env without overwriting."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_SYNC = _REPO / "scripts" / "sync_env.py"
_PG_CREDENTIAL_KEY = "POSTGRES_" + "PASSWORD"


def _run_sync_env(*args: str, env_file: Path) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(_SYNC), *args, "--env-file", str(env_file)]
    return subprocess.run(cmd, cwd=_REPO, capture_output=True, text=True, check=False)


def test_merge_missing_does_not_overwrite(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("POSTGRES_USER=custom\nSMARTD_DEPLOY_PROFILE=dev-docker\n", encoding="utf-8")
    result = _run_sync_env("--profile", "dev", "--merge-missing", env_file=target)
    assert result.returncode == 0, result.stderr
    text = target.read_text(encoding="utf-8")
    assert "POSTGRES_USER=custom" in text
    assert "JWT_SECRET_KEY=" not in text
    assert "BOOTSTRAP_ADMIN_EMAIL=" not in text


def test_merge_missing_adds_non_secret_keys(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("# empty\n", encoding="utf-8")
    result = _run_sync_env("--profile", "dev", "--merge-missing", "--create", env_file=target)
    assert result.returncode == 0, result.stderr
    text = target.read_text(encoding="utf-8")
    for key in ("POSTGRES_USER", "POSTGRES_DB", "PROJECT_STORE", "CHROMA_HOST"):
        assert f"{key}=" in text
    assert "JWT_SECRET_KEY=" not in text
    assert "POSTGRES_PASSWORD=" not in text


def test_check_fails_when_secrets_missing(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("SMARTD_DEPLOY_PROFILE=dev-docker\n", encoding="utf-8")
    result = _run_sync_env("--profile", "dev", "--check", env_file=target)
    assert result.returncode == 1


def test_merge_skips_operator_secrets_for_dev_and_prod(tmp_path: Path) -> None:
    for profile in ("dev", "prod"):
        target = tmp_path / f".env-{profile}"
        target.write_text(f"SMARTD_DEPLOY_PROFILE={profile}-docker\n", encoding="utf-8")
        result = _run_sync_env("--profile", profile, "--merge-missing", "--create", env_file=target)
        assert result.returncode == 0, result.stderr
        text = target.read_text(encoding="utf-8")
        assert "JWT_SECRET_KEY=" not in text
        assert "BOOTSTRAP_ADMIN_EMAIL=" not in text


def test_check_fails_on_placeholder_secrets_for_dev_and_prod(tmp_path: Path) -> None:
    placeholder_env = "\n".join(
        [
            "SMARTD_DEPLOY_PROFILE=dev-docker",
            "PROJECT_STORE=postgres",
            "POSTGRES_USER=smartd",
            f"{_PG_CREDENTIAL_KEY}=changeme",
            "POSTGRES_DB=smartd",
            "DATABASE_URL=postgresql://smartd:changeme@postgres:5432/smartd",
            "JWT_SECRET_KEY=dev-local-only-replace-before-production-min-32-chars",
            "CHROMA_HOST=chroma",
            "CHROMA_PORT=8000",
        ]
    ) + "\n"
    for profile in ("dev", "prod"):
        target = tmp_path / f"placeholder-{profile}.env"
        target.write_text(placeholder_env, encoding="utf-8")
        result = _run_sync_env("--profile", profile, "--check", env_file=target)
        assert result.returncode == 1
        assert "placeholder" in result.stderr.lower() or "changeme" in result.stderr.lower()


def test_defaults_manifest_has_no_model_ids() -> None:
    path = _REPO / "env" / "compose.defaults.env"
    forbidden = (
        "EMBEDDING_MODEL=",
        "RERANKER_MODEL=",
        "MODEL_SERVER_EMBED_URL=",
        "MODEL_SERVER_RERANK_URL=",
        "MODEL_SERVER_JINA_URL=",
    )
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        for prefix in forbidden:
            assert not stripped.startswith(prefix), stripped


def test_defaults_manifest_has_no_secret_placeholders() -> None:
    path = _REPO / "env" / "compose.defaults.env"
    text = path.read_text(encoding="utf-8")
    assert "JWT_SECRET_KEY=" not in text
    assert f"{_PG_CREDENTIAL_KEY}=changeme" not in text
    assert "BOOTSTRAP_ADMIN_EMAIL=" not in text
    assert "BOOTSTRAP_ADMIN_PASSWORD=" not in text
