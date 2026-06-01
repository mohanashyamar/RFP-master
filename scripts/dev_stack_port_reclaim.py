"""Docker port reclaim helpers for dev stack preflight."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


def compose_project_name(root: Path) -> str:
    return (
        os.getenv("COMPOSE_PROJECT_NAME", "").strip()
        or root.name.replace(" ", "-").lower()
    )


def docker_containers_on_port(port: int) -> list[dict[str, str]]:
    try:
        proc = subprocess.run(
            [
                "docker",
                "ps",
                "--filter",
                f"publish={port}",
                "--format",
                "{{.ID}}\t{{.Names}}\t{{.Image}}\t{{.Labels}}",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    rows: list[dict[str, str]] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t", 3)
        if len(parts) < 3:
            continue
        rows.append({
            "id": parts[0],
            "name": parts[1],
            "image": parts[2],
            "labels": parts[3] if len(parts) > 3 else "",
        })
    return rows


def is_smartd_container(row: dict[str, str]) -> bool:
    image = (row.get("image") or "").lower()
    name = (row.get("name") or "").lower()
    labels = (row.get("labels") or "").lower()
    markers = ("smartd", "chromadb/chroma", "mcp-gateway", "ingest-worker", "model-server")
    return any(marker in image or marker in name or marker in labels for marker in markers)


def container_belongs_to_project(row: dict[str, str], project: str) -> bool:
    labels = row.get("labels") or ""
    needle = f"com.docker.compose.project={project}"
    return needle in labels or project in (row.get("name") or "")


def stop_container(container_id: str) -> bool:
    try:
        proc = subprocess.run(
            ["docker", "stop", container_id],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def reclaim_port(port: int, *, reclaim_own: bool, project: str) -> str | None:
    containers = docker_containers_on_port(port)
    if not containers:
        return None
    for row in containers:
        if not is_smartd_container(row):
            continue
        if not reclaim_own or not stop_container(row["id"]):
            continue
        if container_belongs_to_project(row, project):
            return f"stopped own stack container {row['name']}"
        return f"stopped stale SmartD container {row['name']}"
    return None
