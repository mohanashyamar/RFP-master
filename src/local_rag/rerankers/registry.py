"""Rerank provider registry (local MVP)."""

from __future__ import annotations

from typing import Any


def resolve_rerank_provider(manifest: dict[str, Any]) -> str:
  retrieval = manifest.get("retrieval") or {}
  rerank = retrieval.get("rerank") or {}
  return str(rerank.get("provider", "local"))
