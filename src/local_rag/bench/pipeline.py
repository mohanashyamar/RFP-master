"""Ingest a benchmark corpus and score the framework retrieval modes."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from local_rag.bench.cost import directory_bytes, estimate_cost_per_million_chunks
from local_rag.bench.dataset import RetrievalDataset, doc_id_from_source
from local_rag.bench.metrics import collapse_to_docs, evaluate_run, percentile
from local_rag.bench.workspace import ORG_ID, PROJECT_ID, configure_offline_runtime, prepare_workspace

MODES: dict[str, dict[str, Any]] = {
    "bm25": {"providers": "bm25-sparse", "rerank": False},
    "dense": {"providers": "chroma-dense", "rerank": False},
    "hybrid": {"providers": "chroma-dense,bm25-sparse", "rerank": False},
    "hybrid_rerank": {"providers": "chroma-dense,bm25-sparse", "rerank": True},
}


def _runtime_manifest():
    from local_rag.org.context import set_active_org_id
    from local_rag.org.storage import resolve_vector_index_for_project
    from local_rag.project.loader import load_manifest
    from local_rag.project.manifest import ProjectManifest

    set_active_org_id(ORG_ID)
    manifest = load_manifest(PROJECT_ID)
    if manifest is None:
        raise RuntimeError(f"Benchmark project {PROJECT_ID!r} is missing")
    data = manifest.to_dict()
    data["index"] = resolve_vector_index_for_project(PROJECT_ID, manifest.index)
    return ProjectManifest.from_dict(data)


def _reload_runtime() -> None:
    from local_rag.runtime.bootstrap import bootstrap_runtime
    from local_rag.runtime_config.resolver import reload_runtime_config

    reload_runtime_config()
    bootstrap_runtime(apply_active_project=True)


def ingest_corpus(files: list[Path], *, staging_root: Path | None = None) -> dict[str, Any]:
    from local_rag.ingest.pipeline import IngestPipeline
    from local_rag import vectorstore
    from local_rag.project_scope import project_runtime_scope

    _reload_runtime()
    started = time.perf_counter()
    with project_runtime_scope(_runtime_manifest()):
        pipeline = IngestPipeline.from_env()
        try:
            result = pipeline.run(files, clean_first=True, staging_roots=[staging_root] if staging_root else None)
        except Exception as exc:
            if "does not exist" not in str(exc):
                raise
            result = pipeline.run(files, clean_first=False, staging_roots=[staging_root] if staging_root else None)
        if result.errors and any("does not exist" in err for err in result.errors):
            result = pipeline.run(files, clean_first=False, staging_roots=[staging_root] if staging_root else None)
        elapsed = time.perf_counter() - started
        if result.errors:
            raise RuntimeError("Ingest failed: " + "; ".join(result.errors[:8]))
        if not vectorstore.load() or not vectorstore.is_ready():
            raise RuntimeError("Vector store is not ready after ingest.")
        from local_rag.index.bm25_sidecar import get_bm25_sidecar

        get_bm25_sidecar().reload_payload()
        status = vectorstore.status()
        added = result.added
    return {
        "added": added,
        "elapsed_s": elapsed,
        "chunk_count": int(status.chunk_count),
        "embedding_model": status.embedding_model,
    }


def _set_mode(mode: str) -> None:
    spec = MODES[mode]
    os.environ["RETRIEVAL_PROVIDERS"] = str(spec["providers"])
    os.environ["QUERY_VARIANT_MODE"] = "minimal"
    os.environ["QUERY_CACHE_MODE"] = "off"
    os.environ["QUERY_ROUTING_MODE"] = "off"
    os.environ["MULTI_HOP_MODE"] = "off"
    os.environ["RESCUE_MODE"] = "off"
    _reload_runtime()


def _ranked_ids_from_hits(hits: list) -> list[str]:
    ids: list[str] = []
    for hit in hits:
        source = getattr(hit, "source", "") or ""
        ids.append(doc_id_from_source(str(source)))
    return collapse_to_docs(ids)


def _search_mode(query: str, *, top_k: int, rerank: bool) -> tuple[list[str], float]:
    from local_rag import vectorstore
    from local_rag.project_scope import project_runtime_scope
    from local_rag.retrieval import execute_retrieval_strict

    started = time.perf_counter()
    with project_runtime_scope(_runtime_manifest()):
        if not vectorstore.is_ready():
            vectorstore.load()
        if rerank:
            from local_rag.core.active_context import get_active_context

            outcome = execute_retrieval_strict(
                query=query,
                max_results=top_k,
                ctx=get_active_context(),
            )
            hits = list(outcome.results or [])
        else:
            hits, _diag = vectorstore.search_with_diagnostics(
                vectorstore.make_query_variants(query, mode="minimal"),
                top_n=top_k,
            )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return _ranked_ids_from_hits(hits), elapsed_ms


def _ensure_reranker_ready() -> None:
    from local_rag.bench.fetch import RERANKER_MODEL
    from local_rag.core.active_context import get_active_context

    ctx = get_active_context()
    preload = getattr(getattr(ctx, "reranker", None), "preload", None)
    if callable(preload) and not preload():
        raise RuntimeError(f"Reranker is not ready. Start the model server with {RERANKER_MODEL}.")


def _score_one_mode(
    mode: str,
    query_items: list[tuple[str, str]],
    qrels: dict[str, dict[str, float]],
    *,
    top_k: int,
    warmup: int,
) -> dict[str, Any]:
    if mode not in MODES:
        raise ValueError(f"Unknown mode {mode!r}. Choose from {sorted(MODES)}")
    _set_mode(mode)
    rerank = bool(MODES[mode]["rerank"])
    if rerank:
        _ensure_reranker_ready()
    fetch_k = max(top_k, 10)
    for _qid, text in query_items[:warmup]:
        _search_mode(text, top_k=fetch_k, rerank=rerank)
    run: dict[str, list[str]] = {}
    latencies: list[float] = []
    total = len(query_items)
    print(f"scoring {mode}: {total} queries", flush=True)
    for index, (qid, text) in enumerate(query_items, start=1):
        ranked, elapsed_ms = _search_mode(text, top_k=fetch_k, rerank=rerank)
        run[qid] = ranked
        latencies.append(elapsed_ms)
        if index == total or index % 10 == 0:
            print(f"  {mode}: {index}/{total}", flush=True)
    return {
        "metrics": evaluate_run(run, qrels),
        "latency_ms": {
            "p50": percentile(latencies, 50),
            "p95": percentile(latencies, 95),
            "mean": (sum(latencies) / len(latencies)) if latencies else 0.0,
        },
        "providers": MODES[mode]["providers"],
        "rerank": rerank,
    }


def score_modes(
    dataset: RetrievalDataset,
    *,
    modes: list[str],
    top_k: int = 10,
    warmup: int = 2,
) -> dict[str, Any]:
    query_items = list(dataset.queries.items())
    return {
        mode: _score_one_mode(mode, query_items, dataset.qrels, top_k=top_k, warmup=warmup)
        for mode in modes
    }


def maybe_faithfulness(dataset: RetrievalDataset, *, enabled: bool, limit: int = 8) -> dict[str, Any]:
    if not enabled:
        return {"enabled": False, "reason": "off by default; pass --faithfulness to score generated answers"}
    provider = os.getenv("BENCH_LLM_PROVIDER", "").strip() or os.getenv("LLM_PROVIDER", "").strip()
    if not provider:
        return {
            "enabled": False,
            "reason": "Faithfulness requires BENCH_LLM_PROVIDER or LLM_PROVIDER; no model is downloaded.",
        }
    from local_rag.eval.faithfulness import evaluate_faithfulness
    from local_rag.llm import generate
    from local_rag.retrieval import execute_retrieval_strict

    scores: list[float] = []
    for _qid, text in list(dataset.queries.items())[:limit]:
        outcome = execute_retrieval_strict(query=text, max_results=5)
        passages = [getattr(hit, "document", "") for hit in outcome.results]
        context = "\n\n".join(passages)
        answer = generate(text, context)
        report = evaluate_faithfulness(answer, passages)
        scores.append(float(report.score))
    mean = sum(scores) / len(scores) if scores else 0.0
    return {"enabled": True, "provider": provider, "mean_score": mean, "n": len(scores)}


def run_pipeline(
    *,
    dataset: RetrievalDataset,
    work_root: Path,
    modes: list[str],
    faithfulness: bool,
    vcpu_count: int,
) -> dict[str, Any]:
    configure_offline_runtime()
    corpus_dir, files = prepare_workspace(work_root, dataset)
    ingest = ingest_corpus(files, staging_root=corpus_dir)
    scored = score_modes(dataset, modes=modes)
    storage = directory_bytes(work_root / "projects") + directory_bytes(work_root / "services" / "chroma")
    cost = estimate_cost_per_million_chunks(
        chunk_count=int(ingest["chunk_count"] or ingest["added"] or 1),
        ingest_seconds=float(ingest["elapsed_s"]),
        storage_bytes=storage,
        vcpu_count=vcpu_count,
    )
    return {
        "ingest": ingest,
        "modes": scored,
        "cost": cost,
        "faithfulness": maybe_faithfulness(dataset, enabled=faithfulness),
    }
