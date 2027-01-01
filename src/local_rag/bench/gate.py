"""Regression gate: fail when Recall@5 or MRR@10 drop beyond a threshold."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_RECALL_DROP = 0.03
DEFAULT_MRR_DROP = 0.03


@dataclass(frozen=True)
class GateResult:
    passed: bool
    failures: tuple[str, ...]
    compared_mode: str
    recall_at_5: float
    mrr_at_10: float
    baseline_recall_at_5: float
    baseline_mrr_at_10: float


def load_baseline(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Gate baseline not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _mode_metrics(payload: dict[str, Any], mode: str) -> dict[str, float]:
    modes = payload.get("modes") or {}
    row = modes.get(mode) or payload.get(mode) or {}
    metrics = row.get("metrics") if isinstance(row, dict) and "metrics" in row else row
    if not isinstance(metrics, dict):
        raise KeyError(f"No metrics for mode {mode!r}")
    return {
        "recall_at_5": float(metrics["recall_at_5"]),
        "mrr_at_10": float(metrics["mrr_at_10"]),
    }


def check_regression(
    current: dict[str, Any],
    baseline: dict[str, Any],
    *,
    mode: str = "hybrid",
    max_recall_drop: float = DEFAULT_RECALL_DROP,
    max_mrr_drop: float = DEFAULT_MRR_DROP,
) -> GateResult:
    now = _mode_metrics(current, mode)
    base = _mode_metrics(baseline, mode)
    failures: list[str] = []
    if now["recall_at_5"] < base["recall_at_5"] - float(max_recall_drop):
        failures.append(
            f"{mode} Recall@5 dropped from {base['recall_at_5']:.4f} to {now['recall_at_5']:.4f} "
            f"(allowed drop {max_recall_drop:.4f})"
        )
    if now["mrr_at_10"] < base["mrr_at_10"] - float(max_mrr_drop):
        failures.append(
            f"{mode} MRR@10 dropped from {base['mrr_at_10']:.4f} to {now['mrr_at_10']:.4f} "
            f"(allowed drop {max_mrr_drop:.4f})"
        )
    return GateResult(
        passed=not failures,
        failures=tuple(failures),
        compared_mode=mode,
        recall_at_5=now["recall_at_5"],
        mrr_at_10=now["mrr_at_10"],
        baseline_recall_at_5=base["recall_at_5"],
        baseline_mrr_at_10=base["mrr_at_10"],
    )
