"""CLI for the retrieval benchmark harness."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from local_rag.bench.dataset import (
    BENCH_DIR_NAME,
    default_cache_dir,
    load_beir_dir,
    load_gate_fixture,
    repo_root,
    subset_dataset,
)
from local_rag.bench.fetch import fetch_models, fetch_scifact, require_local_models
from local_rag.bench.gate import check_regression, load_baseline
from local_rag.bench.pipeline import MODES, run_pipeline
from local_rag.bench.report import write_json, write_markdown
from local_rag.bench.services import ManagedServices
from local_rag.bench.workspace import configure_offline_runtime


def _git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_root()),
            text=True,
        ).strip()
    except Exception:
        return "unknown"


def _ram_gb() -> float:
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page = os.sysconf("SC_PAGE_SIZE")
        return round((pages * page) / (1024 ** 3), 2)
    except Exception:
        return 0.0


def environment_info() -> dict[str, object]:
    cpu = platform.processor() or platform.machine()
    try:
        model = Path("/proc/cpuinfo").read_text(encoding="utf-8")
        for line in model.splitlines():
            if line.lower().startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu": cpu,
        "vcpu_count": os.cpu_count() or 1,
        "ram_gb": _ram_gb(),
    }


def _load_dataset(args: argparse.Namespace):
    if args.dataset == "gate":
        dataset = load_gate_fixture()
    elif args.dataset == "scifact":
        root = fetch_scifact(offline=args.offline)
        dataset = load_beir_dir(root, name="scifact", split="test")
    else:
        raise ValueError(f"Unknown dataset {args.dataset}")
    max_docs = args.max_docs
    max_queries = args.max_queries
    if args.dataset == "scifact" and not getattr(args, "full", False):
        if max_docs is None:
            max_docs = 650
        if max_queries is None:
            max_queries = 50
    return subset_dataset(
        dataset,
        max_docs=max_docs,
        max_queries=max_queries,
        seed=args.seed,
    )


def cmd_fetch_dataset(args: argparse.Namespace) -> int:
    path = fetch_scifact(offline=False)
    print(f"SciFact ready at {path}")
    return 0


def cmd_fetch_models(args: argparse.Namespace) -> int:
    written = fetch_models(allow_download=bool(args.allow_download))
    for model_id, path in written.items():
        print(f"{model_id} -> {path}")
    return 0


def _run_benchmark(args: argparse.Namespace, *, dataset_name: str) -> dict:
    configure_offline_runtime()
    args.dataset = dataset_name
    dataset = _load_dataset(args)
    need_reranker = "hybrid_rerank" in args.modes
    require_local_models(need_reranker=need_reranker)
    default_work = repo_root() / BENCH_DIR_NAME / ("gate-workspace" if dataset_name == "gate" else "workspace")
    work_root = Path(args.work_dir) if args.work_dir else default_work
    if work_root.exists() and BENCH_DIR_NAME in work_root.resolve().parts:
        shutil.rmtree(work_root)
    services = ManagedServices()
    try:
        services.start(work_root / "services", need_reranker=need_reranker)
        result = run_pipeline(
            dataset=dataset,
            work_root=work_root,
            modes=list(args.modes),
            faithfulness=bool(args.faithfulness),
            vcpu_count=os.cpu_count() or 1,
        )
    finally:
        services.stop()
    env = environment_info()
    payload = {
        "schema": "nexus-rag-retrieval-bench-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "commit": _git_sha(),
        "seed": args.seed,
        "embedding_model": "BAAI/bge-m3",
        "reranker_model": "BAAI/bge-reranker-base",
        "vector_backend": "chroma",
        "environment": env,
        "dataset": {
            "name": dataset.name,
            "split": dataset.split,
            "doc_count": dataset.doc_count,
            "query_count": dataset.query_count,
            "license": dataset.license,
            "cache_dir": str(default_cache_dir()),
        },
        "modes": result["modes"],
        "ingest": result["ingest"],
        "cost": result["cost"],
        "faithfulness": result["faithfulness"],
        "limitations": [
            "Default SciFact run uses a seed-13 subset of 650 documents and 50 queries; gold documents for the selected queries are retained. Pass --full for the complete 5,183-document corpus and all 300 test queries.",
            "The harness binds a platform-admin principal because SciFact has no document ACL; otherwise the API path overfetches candidates for a missing principal.",
            "SciFact abstracts are short; most documents become a single chunk.",
            "Framework BM25 uses rank-bm25, so scores are not identical to Anserini BM25.",
            "Latency is measured on this host after a short warmup and includes HTTP embedding.",
            "Cost figures use stated planning rates, not a cloud bill.",
            "Faithfulness stays off unless --faithfulness is set and an LLM provider is configured.",
        ],
    }
    return payload


def cmd_run(args: argparse.Namespace) -> int:
    payload = _run_benchmark(args, dataset_name=args.dataset)
    json_path = Path(args.json_out)
    md_path = Path(args.md_out)
    write_json(json_path, payload)
    write_markdown(md_path, payload)
    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")
    for mode, row in payload["modes"].items():
        metrics = row["metrics"]
        print(
            f"{mode}: R@5={metrics['recall_at_5']:.4f} R@10={metrics['recall_at_10']:.4f} "
            f"MRR@10={metrics['mrr_at_10']:.4f} nDCG@10={metrics['ndcg_at_10']:.4f}"
        )
    return 0


def cmd_gate(args: argparse.Namespace) -> int:
    args.dataset = "gate"
    args.max_docs = None
    args.max_queries = None
    args.faithfulness = False
    if not args.modes:
        args.modes = ["bm25", "dense", "hybrid"]
    payload = _run_benchmark(args, dataset_name="gate")
    json_path = Path(args.json_out)
    write_json(json_path, payload)
    baseline = load_baseline(Path(args.baseline))
    result = check_regression(
        payload,
        baseline,
        mode=args.gate_mode,
        max_recall_drop=args.max_recall_drop,
        max_mrr_drop=args.max_mrr_drop,
    )
    print(
        f"gate {result.compared_mode}: Recall@5={result.recall_at_5:.4f} "
        f"(baseline {result.baseline_recall_at_5:.4f}) "
        f"MRR@10={result.mrr_at_10:.4f} (baseline {result.baseline_mrr_at_10:.4f})"
    )
    if result.passed:
        print("gate passed")
        return 0
    for failure in result.failures:
        print(failure, file=sys.stderr)
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nexus RAG Platform retrieval benchmark")
    sub = parser.add_subparsers(dest="command", required=True)

    fetch_ds = sub.add_parser("fetch-dataset", help="Download BEIR SciFact into .bench/datasets")
    fetch_ds.set_defaults(func=cmd_fetch_dataset)

    fetch_m = sub.add_parser("fetch-models", help="Check or download pinned local weights")
    fetch_m.add_argument(
        "--allow-download",
        action="store_true",
        help="Manual opt-in to download BAAI/bge-m3 and BAAI/bge-reranker-base",
    )
    fetch_m.set_defaults(func=cmd_fetch_models)

    def add_run_flags(target: argparse.ArgumentParser) -> None:
        target.add_argument("--dataset", choices=("scifact", "gate"), default="scifact")
        target.add_argument("--modes", nargs="+", default=list(MODES), choices=list(MODES))
        target.add_argument("--max-docs", type=int, default=None)
        target.add_argument("--full", action="store_true", help="Use the complete SciFact corpus and all test queries")
        target.add_argument("--max-queries", type=int, default=None)
        target.add_argument("--seed", type=int, default=13)
        target.add_argument("--offline", action="store_true", help="Do not download the dataset")
        target.add_argument("--faithfulness", action="store_true")
        target.add_argument("--work-dir", default="")
        target.add_argument("--json-out", default=str(repo_root() / "docs" / "benchmarks" / "results.json"))
        target.add_argument("--md-out", default=str(repo_root() / "docs" / "benchmarks" / "README.md"))

    run = sub.add_parser("run", help="Ingest, retrieve, and write JSON + Markdown reports")
    add_run_flags(run)
    run.set_defaults(func=cmd_run)

    gate = sub.add_parser("gate", help="Run the small fixture and fail on metric regression")
    add_run_flags(gate)
    gate.set_defaults(
        dataset="gate",
        modes=["bm25", "dense", "hybrid"],
        json_out=str(repo_root() / BENCH_DIR_NAME / "gate_results.json"),
        md_out=str(repo_root() / BENCH_DIR_NAME / "gate_report.md"),
        func=cmd_gate,
    )
    gate.add_argument("--baseline", default=str(repo_root() / "eval" / "bench" / "gate_baseline.json"))
    gate.add_argument("--gate-mode", default="hybrid")
    gate.add_argument("--max-recall-drop", type=float, default=0.03)
    gate.add_argument("--max-mrr-drop", type=float, default=0.03)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 2
