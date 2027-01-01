"""Write machine-readable benchmark JSON and a Markdown report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _fmt(value: object, digits: int = 4) -> str:
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def render_markdown(payload: dict[str, Any]) -> str:
    env = payload.get("environment") or {}
    dataset = payload.get("dataset") or {}
    cost = payload.get("cost") or {}
    lines = [
        "# Retrieval benchmark",
        "",
        "Reproducible retrieval quality and indexing-cost measurements for Nexus RAG Platform.",
        "Numbers below were produced by `python -m local_rag.bench run` on the recorded commit.",
        "",
        "## Reproduction",
        "",
        "```bash",
        "python -m local_rag.bench fetch-dataset",
        "python -m local_rag.bench fetch-models --allow-download   # manual opt-in; never automatic",
        "python -m local_rag.bench run --dataset scifact --offline --max-docs 650 --max-queries 50",
        "python -m local_rag.bench gate",
        "```",
        "",
        "The stack stays offline unless you opt in: `HF_HUB_OFFLINE=1` and `ALLOW_MODEL_AUTO_DOWNLOAD=false`.",
        "Missing weights fail with a clear error instead of downloading.",
        "",
        "## Environment",
        "",
        f"- Commit: `{payload.get('commit', '')}`",
        f"- Seed: `{payload.get('seed', '')}`",
        f"- Python: `{env.get('python', '')}`",
        f"- Platform: `{env.get('platform', '')}`",
        f"- CPU: `{env.get('cpu', '')}` ({env.get('vcpu_count', '')} vCPU)",
        f"- RAM: `{env.get('ram_gb', '')} GiB`",
        f"- Embedding model: `{payload.get('embedding_model', '')}`",
        f"- Reranker: `{payload.get('reranker_model', '')}`",
        f"- Vector backend: `{payload.get('vector_backend', '')}`",
        "",
        "## Dataset",
        "",
        f"- Name: **{dataset.get('name', '')}** ({dataset.get('split', '')} split)",
        f"- Documents: {dataset.get('doc_count', '')}",
        f"- Queries: {dataset.get('query_count', '')}",
        f"- License: claims {dataset.get('license', {}).get('claims', '')}; "
        f"abstracts {dataset.get('license', {}).get('abstracts', '')}",
        f"- Upstream: {dataset.get('license', {}).get('upstream_license', '')}",
        "",
        "SciFact is downloaded at run time and is not redistributed in this repository.",
        "",
        "## Results",
        "",
        "| Mode | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | p50 ms | p95 ms |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, row in (payload.get("modes") or {}).items():
        metrics = row.get("metrics") or {}
        latency = row.get("latency_ms") or {}
        lines.append(
            "| {mode} | {r5} | {r10} | {mrr} | {ndcg} | {p50} | {p95} |".format(
                mode=mode,
                r5=_fmt(metrics.get("recall_at_5", 0.0)),
                r10=_fmt(metrics.get("recall_at_10", 0.0)),
                mrr=_fmt(metrics.get("mrr_at_10", 0.0)),
                ndcg=_fmt(metrics.get("ndcg_at_10", 0.0)),
                p50=_fmt(latency.get("p50", 0.0), 1),
                p95=_fmt(latency.get("p95", 0.0), 1),
            )
        )
    lines.extend(
        [
            "",
            "Modes:",
            "",
            "- `bm25`: framework BM25 sidecar only (`rank-bm25`, not Anserini/Lucene).",
            "- `dense`: Chroma dense retrieval with `BAAI/bge-m3`.",
            "- `hybrid`: dense + BM25 fused with weighted RRF.",
            "- `hybrid_rerank`: hybrid candidates reranked with `BAAI/bge-reranker-base`.",
            "",
            "Adaptive query routing, multi-hop, rescue, and query cache were turned off so the ranking metrics stay comparable across modes. Query variant mode was `minimal`.",
            "",
            "## Indexing cost (estimated)",
            "",
            f"- Chunks indexed: {cost.get('chunk_count', '')}",
            f"- Ingest wall time: {_fmt(cost.get('ingest_seconds', 0.0), 1)} s",
            f"- Index storage: {_fmt(cost.get('storage_gb', 0.0), 4)} GiB",
            f"- Compute USD / 1M chunks: {_fmt(cost.get('compute_usd_per_million_chunks', 0.0), 2)}",
            f"- Storage USD / 1M chunks-month: {_fmt(cost.get('storage_usd_per_million_chunks_month', 0.0), 2)}",
            f"- First-month total USD / 1M chunks: {_fmt(cost.get('total_usd_per_million_chunks_first_month', 0.0), 2)}",
            "",
            str(cost.get("assumptions") or ""),
            "",
            "## Published reference numbers (not run here)",
            "",
            "Hosted competitors (Glean, Vectara, Bedrock Knowledge Bases, Azure AI Search) were not run.",
            "The figures below are published BEIR SciFact nDCG@10 scores for context only.",
            "",
            "| System | SciFact nDCG@10 | Source |",
            "|---|---:|---|",
            "| BM25 (Anserini) | 0.665 | [Thakur et al., BEIR 2021, Table 2](https://arxiv.org/abs/2104.08663) |",
            "| TAS-B | 0.643 | same |",
            "| ColBERT | 0.671 | same |",
            "| BM25+CE | 0.688 | same |",
            "| BM25 | 0.665 | [Kamalloo et al., BEIR resources 2023, Table 2](https://arxiv.org/abs/2306.07471) |",
            "| Contriever | 0.677 | same |",
            "",
            "These published systems use different tokenizers, BM25 implementations, and evaluation harnesses.",
            "They are labeled citations, not measurements from this repository.",
            "",
            "## Limitations",
            "",
        ]
    )
    for item in payload.get("limitations") or []:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown(payload), encoding="utf-8")
