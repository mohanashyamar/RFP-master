"""Compose interpolation receives POSTGRES_* from .env."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[1]


def _compose_command() -> list[str] | None:
    """Prefer the Compose v2 plugin (``docker compose``), falling back to standalone ``docker-compose``."""
    for candidate in (["docker", "compose"], ["docker-compose"]):
        if shutil.which(candidate[0]) is None:
            continue
        probe = subprocess.run([*candidate, "version"], capture_output=True, text=True, check=False)
        if probe.returncode == 0:
            return list(candidate)
    return None


def test_compose_config_resolves_postgres_from_env(tmp_path: Path) -> None:
    compose = _compose_command()
    if compose is None:
        pytest.skip("neither 'docker compose' nor 'docker-compose' is available")
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "POSTGRES_USER=smartd",
                "POSTGRES_PASSWORD=changeme",
                "POSTGRES_DB=smartd",
                "DATABASE_URL=postgresql://smartd:changeme@postgres:5432/smartd",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    cmd = [
        *compose,
        "-f",
        "docker-compose.yml",
        "-f",
        "docker-compose.raas.yml",
        "--env-file",
        str(env_file),
        "config",
    ]
    result = subprocess.run(
        cmd,
        cwd=_REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "POSTGRES_USER" not in result.stderr or "not set" not in result.stderr.lower()
    assert "smartd" in result.stdout
