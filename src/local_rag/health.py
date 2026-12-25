"""Unified system health probe for API, MCP, and RAGApp."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.core.context import RAGContext
from local_rag.logger import log


@dataclass(frozen=True)
class SystemHealth:
    started: bool
    vector_store: bool
    reranker: bool
    llm: bool
    models: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "started": self.started,
            "vector_store": self.vector_store,
            "reranker": self.reranker,
            "llm": self.llm,
            "models": dict(self.models),
        }


def probe_health(ctx: RAGContext | None = None, *, use_active_context: bool = True) -> SystemHealth:
    """Probe vector store, reranker, LLM, and model server readiness from context."""
    from local_rag.core.active_context import get_active_context
    from local_rag.generation.config import generation_from_manifest
    from local_rag.models.routing import (
        embedding_inference_configured,
        reranker_inference_configured,
    )

    if ctx is None and use_active_context:
        try:
            ctx = get_active_context()
        except RuntimeError:
            ctx = None
    if ctx is None:
        return SystemHealth(
            started=False,
            vector_store=False,
            reranker=False,
            llm=False,
            models={},
        )
    started = True
    cfg = ctx.config
    manifest = ctx.manifest if isinstance(ctx.manifest, dict) else None
    model_status = {
        "embedding_server": embedding_inference_configured(
            cfg.models.embedding_model,
            manifest,
        ),
        "reranker_server": reranker_inference_configured(
            cfg.models.reranker_model,
            manifest,
        ),
    }
    gen_cfg = generation_from_manifest(ctx.manifest)
    llm_ready = (
        not gen_cfg.enabled
        or bool(cfg.models.llm_provider.strip() and cfg.models.llm_model.strip())
    )
    return SystemHealth(
        started=started,
        vector_store=ctx.index_backend.is_ready(),
        reranker=ctx.reranker.is_ready(),
        llm=llm_ready,
        models=model_status,
    )


def chroma_reachable() -> bool:
    from local_rag.vectorstore.chroma_client import chroma_http_enabled, chroma_server_heartbeat

    if not chroma_http_enabled():
        return True
    try:
        chroma_server_heartbeat()
        return True
    except Exception as exc:
        log.warning("[health] chroma unreachable: %s", exc)
        return False


def _embedding_server_base_url(model_id: str | None = None) -> str:
    import os

    from local_rag import config
    from local_rag.models.routing import resolve_embedding_server_url

    mid = (model_id or config.EMBEDDING_MODEL or "").strip()
    return resolve_embedding_server_url(mid) or os.getenv("EMBEDDING_SERVER_URL", "").strip()


def embedding_server_required() -> bool:
    return bool(_embedding_server_base_url())


def embedding_server_required_for_model(model_id: str) -> bool:
    return bool(_embedding_server_base_url(model_id))


def _embedding_model_loaded(caps: dict[str, Any], model_id: str) -> bool:
    loaded_block = caps.get("loaded") if isinstance(caps.get("loaded"), dict) else {}
    loaded = {str(m) for m in (loaded_block.get("embedding") or []) if m}
    local_models = {str(m) for m in (caps.get("local_models") or []) if m}
    return bool(model_id and (model_id in loaded or model_id in local_models))


def _ready_from_server_capabilities(caps: dict[str, Any], model_id: str) -> bool:
    defaults = caps.get("defaults") if isinstance(caps.get("defaults"), dict) else {}
    embed_default = str(defaults.get("embedding", "") or "").strip()
    if not embed_default:
        return False
    policy = str(caps.get("policy", "") or "").strip().lower()
    if policy == "lazy_hf" and not caps.get("offline"):
        return True
    return _embedding_model_loaded(caps, model_id)


def _ready_from_health_endpoint(base: str, timeout_s: float) -> bool:
    import httpx

    try:
        with httpx.Client(timeout=timeout_s) as client:
            response = client.get(f"{base.rstrip('/')}/health")
            if response.status_code != 200:
                return False
            payload = response.json()
            if isinstance(payload, dict) and payload.get("ready") is False:
                return False
            if isinstance(payload, dict) and payload.get("status") == "loading":
                return False
            return True
    except Exception as exc:
        log.warning("[health] embedding server health check failed: %s", exc)
        return False


def embedding_server_ready_for_ingest(
    *,
    model_id: str | None = None,
    timeout_s: float = 10.0,
) -> bool:
    """True when the HTTP embedding server is reachable and reports valid capabilities."""
    from local_rag import config
    from local_rag.models.routing import catalog_server_for_model
    from local_rag.models.server_probe import fetch_server_capabilities

    mid = (model_id or config.EMBEDDING_MODEL or "").strip()
    base = _embedding_server_base_url(model_id)
    if not base:
        return True
    server_id = catalog_server_for_model(mid) if mid else ""
    if server_id:
        caps = fetch_server_capabilities(server_id, timeout_s=timeout_s, use_cache=False)
        if caps is None:
            return False
        return _ready_from_server_capabilities(caps, mid)
    return _ready_from_health_endpoint(base, timeout_s)


def embedding_not_ready_message(
    *,
    model_id: str = "",
    server_id: str = "",
) -> str:
    target = server_id or "model-server"
    model_part = f" for model '{model_id}'" if model_id else ""
    return (
        f"Embedding model server ({target}) is not ready{model_part}. "
        "Ensure the container is running and reachable, then try again."
    )


def model_server_reachable() -> bool | None:
    import os

    import httpx

    from local_rag import config
    from local_rag.models.routing import resolve_embedding_server_url, resolve_reranker_server_url

    embed_url = resolve_embedding_server_url(config.EMBEDDING_MODEL) or os.getenv(
        "EMBEDDING_SERVER_URL", ""
    ).strip()
    rerank_url = resolve_reranker_server_url(config.RERANKER_MODEL) or os.getenv(
        "RERANKER_SERVER_URL", ""
    ).strip()
    if not embed_url and not rerank_url:
        return None
    if embed_url and not embedding_server_ready_for_ingest(model_id=config.EMBEDDING_MODEL):
        return False
    for base in {rerank_url}:
        if not base:
            continue
        try:
            with httpx.Client(timeout=5.0) as client:
                response = client.get(f"{base.rstrip('/')}/health")
                if response.status_code >= 400:
                    return False
        except Exception as exc:
            log.warning("[health] model server unreachable: %s", exc)
            return False
    return True


def disk_usage_for_path(path) -> dict[str, float]:
    import shutil
    from pathlib import Path

    target = Path(path)
    if not target.exists():
        target = target.parent if target.parent.exists() else Path.cwd()
    usage = shutil.disk_usage(target)
    used_pct = (usage.used / usage.total * 100.0) if usage.total else 0.0
    return {
        "path": str(target),
        "total_gb": round(usage.total / (1024 ** 3), 2),
        "free_gb": round(usage.free / (1024 ** 3), 2),
        "used_pct": round(used_pct, 2),
    }
def _probe_postgres_dsn(dsn: str, *, timeout_s: float = 2.0, label: str = "postgres") -> bool:
    import math

    import psycopg

    connect_timeout = max(1, int(math.ceil(timeout_s)))
    stmt_timeout_ms = max(200, int(timeout_s * 1000))
    try:
        with psycopg.connect(
            dsn,
            connect_timeout=connect_timeout,
            options=f"-c statement_timeout={stmt_timeout_ms}",
        ) as conn:
            row = conn.execute("SELECT 1").fetchone()
            return bool(row and row[0] == 1)
    except Exception as exc:
        log.warning("[health] %s unreachable: %s", label, exc)
        return False


def postgres_reachable(timeout_s: float = 2.0) -> bool | None:
    """Fast, bounded readiness check for the management PostgreSQL database."""
    import os

    from local_rag.db import postgres as pg_mod

    if not pg_mod.is_postgres_store_enabled():
        return None
    pool = getattr(pg_mod, "_pool", None)
    if pool is not None:
        try:
            with pool.connection(timeout=timeout_s) as conn:
                stmt_timeout_ms = max(200, int(timeout_s * 1000))
                conn.execute(f"SET LOCAL statement_timeout = {stmt_timeout_ms}")
                row = conn.execute("SELECT 1").fetchone()
                return bool(row and row[0] == 1)
        except Exception as exc:
            log.warning("[health] postgres pool probe failed: %s", exc)
            return False
    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        return False
    return _probe_postgres_dsn(dsn, timeout_s=timeout_s, label="postgres")


def pgvector_reachable(timeout_s: float = 2.0) -> bool | None:
    """Fast, bounded readiness check for the pgvector database when configured."""
    import os

    from local_rag.db.pgvector_pool import resolve_pgvector_dsn
    from local_rag.db.postgres import is_postgres_store_enabled
    from local_rag.index.runtime_status import active_backend_name

    explicit_dsn = os.getenv("PGVECTOR_DSN", "").strip()
    if not explicit_dsn:
        if not is_postgres_store_enabled() or active_backend_name() != "pgvector":
            return None
    dsn = explicit_dsn or resolve_pgvector_dsn()
    if not dsn:
        return None
    return _probe_postgres_dsn(dsn, timeout_s=timeout_s, label="pgvector")


def redis_reachable(timeout_s: float = 2.0) -> bool | None:
    """Fast, bounded readiness check for Redis when REDIS_URL is configured."""
    import os

    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return None
    client = None
    try:
        import redis

        client = redis.from_url(
            url,
            socket_connect_timeout=timeout_s,
            socket_timeout=timeout_s,
        )
        return bool(client.ping())
    except Exception as exc:
        log.warning("[health] redis unreachable: %s", exc)
        return False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
