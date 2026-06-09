"""Shared helpers for embed and rerank model-server containers."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def server_id() -> str:
    return (os.getenv("SERVER_ID") or "model-server").strip()


def read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def defaults_from_registry_files() -> tuple[str, str]:
    servers_path = Path(os.getenv("SERVERS_JSON_PATH", "/app/models/servers.json"))
    sid = server_id()
    for row in read_json(servers_path).get("servers") or []:
        if not isinstance(row, dict) or str(row.get("id", "")) != sid:
            continue
        embed = str(row.get("default_embedding", "") or "").strip()
        rerank = str(row.get("default_reranker", "") or "").strip()
        if embed or rerank:
            return embed, rerank
    stacks_path = Path(os.getenv("SEARCH_STACKS_PATH", "/app/models/search_stacks.json"))
    data = read_json(stacks_path)
    default_id = str(data.get("default_stack_id", "") or "").strip()
    stacks = data.get("stacks") if isinstance(data.get("stacks"), list) else []
    for row in stacks:
        if isinstance(row, dict) and str(row.get("id", "")) == default_id:
            return (
                str(row.get("embedding_model", "") or "").strip(),
                str(row.get("reranker_model", "") or "").strip(),
            )
    return "", ""


def default_embed_id() -> str:
    env_val = os.getenv("EMBEDDING_MODEL", "").strip()
    stack_embed, _ = defaults_from_registry_files()
    resolved = env_val or stack_embed
    if not resolved:
        raise RuntimeError("EMBEDDING_MODEL env or models/search_stacks.json default stack required")
    return resolved


def default_rerank_id() -> str:
    env_val = os.getenv("RERANKER_MODEL", "").strip()
    _, stack_rerank = defaults_from_registry_files()
    resolved = env_val or stack_rerank
    if not resolved:
        raise RuntimeError("RERANKER_MODEL env or models/search_stacks.json default stack required")
    return resolved


def log_model_load_context(role: str) -> None:
    logging.basicConfig(level=logging.INFO)
    logger.info(
        "model-server startup role=%s server_id=%s HF_HOME=%s HF_HUB_OFFLINE=%s",
        role,
        server_id(),
        os.getenv("HF_HOME", "/app/.cache/huggingface"),
        os.getenv("HF_HUB_OFFLINE", ""),
    )


def local_dir_name(model_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", model_id.strip()).strip("-")


def hub_id_from_local_dir(dir_name: str) -> str:
    if "/" in dir_name:
        return dir_name
    idx = dir_name.find("-")
    if idx <= 0:
        return dir_name
    return f"{dir_name[:idx]}/{dir_name[idx + 1:]}"


def resolve_local_model_ref(model_id: str) -> str:
    root = Path(os.getenv("LOCAL_MODELS_DIR", "/app/models/local"))
    if root.is_dir():
        candidate = root / local_dir_name(model_id)
        if candidate.is_dir():
            return str(candidate)
    return model_id


def scan_local_model_ids() -> list[str]:
    root = Path(os.getenv("LOCAL_MODELS_DIR", "/app/models/local"))
    if not root.is_dir():
        return []
    return sorted(hub_id_from_local_dir(p.name) for p in root.iterdir() if p.is_dir())


def preload_enabled() -> bool:
    return os.getenv("MODEL_SERVER_PRELOAD", "false").strip().lower() in {"1", "true", "yes"}


def listen_port(default: str = "8002") -> int:
    return int(os.getenv("MODEL_SERVER_PORT", default))
