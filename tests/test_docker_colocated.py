"""Docker packaging helpers."""

from __future__ import annotations

from pathlib import Path


def test_entrypoint_seeds_workspace_v3() -> None:
    text = Path("docker/api/entrypoint.sh").read_text(encoding="utf-8")
    assert "schema_version: 3" in text
    assert "organizations: []" in text


def test_colocated_compose_and_runner_exist() -> None:
    root = Path(".")
    assert (root / "docker-compose.colocated.yml").is_file()
    assert (root / "docker/api/run-api-mcp.sh").is_file()
    compose = (root / "docker-compose.colocated.yml").read_text(encoding="utf-8")
    assert "run-api-mcp.sh" in compose
    assert "aliases:" in compose
    assert "mcp-gateway" in compose


def test_docker_dev_handoff_files_exist() -> None:
    root = Path(".")
    assert (root / "run-docker-dev.ps1").is_file()
    assert (root / ".env.docker.dev.example").is_file()
    dev_env = (root / ".env.docker.dev.example").read_text(encoding="utf-8")
    assert "LOCAL_RAG_DEV_MODE=1" in dev_env
    script = (root / "run-docker-dev.ps1").read_text(encoding="utf-8")
    assert "docker-compose.colocated.yml" in script
    assert "worker" in script
