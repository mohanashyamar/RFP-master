"""Run retrieval gold-set evaluation (MRR/recall regression gate)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from local_rag.eval.metrics import recall_at_k, row_passes
from local_rag.retrieval import execute_retrieval_strict


def _default_gold_path() -> Path:
    return Path(__file__).resolve().parents[3] / "eval" / "retrieval_gold.jsonl"


def load_gold_rows(path: Path) -> list[dict]:
    if not path.is_file():
        raise FileNotFoundError(f"Gold file not found: {path}")
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text:
            rows.append(json.loads(text))
    return rows


def run_eval(
    *,
    gold_path: Path,
    top_k: int,
    min_recall: float,
) -> int:
    from local_rag.runtime.bootstrap import bootstrap_runtime
    from local_rag import vectorstore

    bootstrap_runtime(apply_active_project=True)
    if not vectorstore.load() or not vectorstore.is_ready():
        print("Vector store is not ready.", file=sys.stderr)
        return 2
    rows = load_gold_rows(gold_path)
    if not rows:
        print(f"No gold rows in {gold_path}", file=sys.stderr)
        return 2
    outcomes = []
    for row in rows:
        query = str(row.get("query") or "").strip()
        outcome = execute_retrieval_strict(query=query, max_results=top_k)
        outcomes.append(outcome)
        ok = row_passes(outcome, row, top_k=top_k)
        print(f"{'PASS' if ok else 'FAIL'} | {query[:80]} | status={outcome.status}")
    recall = recall_at_k(rows, outcomes, top_k=top_k)
    print(f"\nRecall@{top_k}: {recall:.2%} ({int(recall * len(rows))}/{len(rows)})")
    if recall < min_recall:
        print(f"Below threshold {min_recall:.2%}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate retrieval against a gold JSONL set.")
    parser.add_argument("--gold", type=Path, default=_default_gold_path(), help="Gold JSONL path")
    parser.add_argument("--top-k", type=int, default=5, help="Top-k results to score")
    parser.add_argument(
        "--min-recall",
        type=float,
        default=0.0,
        help="Exit 1 when recall@k is below this value (0 disables gate)",
    )
    args = parser.parse_args(argv)
    return run_eval(gold_path=args.gold, top_k=args.top_k, min_recall=args.min_recall)


if __name__ == "__main__":
    raise SystemExit(main())
