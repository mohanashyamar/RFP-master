"""Seed model_catalog from legacy catalog.json.

Revision ID: 014
Revises: 013
Create Date: 2026-06-12

"""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "014"
down_revision: Union[str, None] = "013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ROOT = Path(__file__).resolve().parents[2]
_CATALOG_PATH = _ROOT / "alembic" / "seeds" / "catalog.json"


def _models_root() -> str:
    return (os.getenv("MODELS_ROOT") or "/models").strip().rstrip("/") or "/models"


def _sanitize_repo_dir(repo_id: str) -> str:
    cleaned = repo_id.strip().replace("/", "__")
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", cleaned).strip("-") or "model"


def _local_dir(model_class: str, repo_id: str) -> str | None:
    if model_class not in {"offline_embedding", "offline_reranking", "offline_llm"}:
        return None
    subdir = {
        "offline_embedding": "embedding",
        "offline_reranking": "reranking",
        "offline_llm": "llm",
    }[model_class]
    return f"{_models_root()}/{subdir}/{_sanitize_repo_dir(repo_id)}"


def _model_class_for_role(role: str) -> str:
    if (role or "").strip().lower() == "rerank":
        return "offline_reranking"
    return "offline_embedding"


def _should_skip_local_dir(entry: dict[str, Any]) -> bool:
    cloud = str(entry.get("cloud_inference_provider") or "").strip()
    server = str(entry.get("server") or "").strip()
    return bool(cloud) and not server


def _insert_model(connection: Any, entry: dict[str, Any]) -> str:
    role = str(entry.get("role") or "embedding")
    model_class = _model_class_for_role(role)
    repo_id = str(entry["id"])
    model_id = str(uuid.uuid4())
    local_dir = None if _should_skip_local_dir(entry) else _local_dir(model_class, repo_id)
    connection.execute(
        text(
            """
            INSERT INTO model_catalog (
                id, repo_id, display_name, model_class, status, download_pct,
                local_dir, embedding_dim, max_tokens, query_style, embedding_family,
                cloud_inference_provider, cloud_model_id, compatible_rerankers,
                endpoint, recommended_chunk_tokens, recommended_overlap_tokens,
                rerank_passage_tokens, min_recommended_ram_gb,
                block_on_insufficient_hardware, tier, provider, role, activated_at
            ) VALUES (
                :id, :repo_id, :display_name, CAST(:model_class AS model_class),
                CAST('active' AS model_status), 100,
                :local_dir, :embedding_dim, :max_tokens, :query_style, :embedding_family,
                :cloud_inference_provider, :cloud_model_id, CAST(:compatible_rerankers AS jsonb),
                :endpoint, :recommended_chunk_tokens, :recommended_overlap_tokens,
                :rerank_passage_tokens, :min_recommended_ram_gb,
                :block_on_insufficient_hardware, :tier, :provider, :role, now()
            )
            ON CONFLICT (repo_id, model_class) DO NOTHING
            """
        ),
        {
            "id": model_id,
            "repo_id": repo_id,
            "display_name": repo_id,
            "model_class": model_class,
            "local_dir": local_dir,
            "embedding_dim": entry.get("dimensions"),
            "max_tokens": entry.get("max_input_tokens"),
            "query_style": entry.get("query_style"),
            "embedding_family": entry.get("embedding_family"),
            "cloud_inference_provider": entry.get("cloud_inference_provider"),
            "cloud_model_id": entry.get("cloud_model_id"),
            "compatible_rerankers": json.dumps(entry.get("compatible_rerankers") or []),
            "endpoint": entry.get("endpoint"),
            "recommended_chunk_tokens": entry.get("recommended_chunk_tokens"),
            "recommended_overlap_tokens": entry.get("recommended_overlap_tokens"),
            "rerank_passage_tokens": entry.get("rerank_passage_tokens"),
            "min_recommended_ram_gb": entry.get("min_recommended_ram_gb"),
            "block_on_insufficient_hardware": bool(entry.get("block_on_insufficient_hardware", False)),
            "tier": str(entry.get("tier") or "curated"),
            "provider": str(entry.get("provider") or "local"),
            "role": role,
        },
    )
    row = connection.execute(
        text(
            """
            SELECT id FROM model_catalog
            WHERE repo_id = :repo_id
              AND model_class = CAST(:model_class AS model_class)
            """
        ),
        {"repo_id": repo_id, "model_class": model_class},
    ).fetchone()
    if row is None:
        raise RuntimeError(f"Failed to seed catalog row for {repo_id}")
    return str(row[0])


def upgrade() -> None:
    if not _CATALOG_PATH.is_file():
        return
    catalog = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    connection = op.get_bind()
    for entry in catalog.get("models") or []:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        _insert_model(connection, entry)


def downgrade() -> None:
    op.execute("DELETE FROM model_catalog")
