"""Regression gate logic against a committed baseline shape."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from local_rag.bench.gate import check_regression, load_baseline
from local_rag.bench.report import render_markdown


def _payload(recall: float, mrr: float) -> dict:
    return {
        "modes": {
            "hybrid": {
                "metrics": {
                    "recall_at_5": recall,
                    "recall_at_10": recall,
                    "mrr_at_10": mrr,
                    "ndcg_at_10": mrr,
                }
            }
        }
    }


def test_gate_passes_within_threshold() -> None:
    result = check_regression(_payload(0.90, 0.80), _payload(0.91, 0.82), max_recall_drop=0.03, max_mrr_drop=0.03)
    assert result.passed
    assert result.failures == ()


def test_gate_fails_when_recall_drops() -> None:
    result = check_regression(_payload(0.80, 0.80), _payload(0.90, 0.80), max_recall_drop=0.03, max_mrr_drop=0.03)
    assert not result.passed
    assert any("Recall@5" in item for item in result.failures)


def test_gate_fails_when_mrr_drops() -> None:
    result = check_regression(_payload(0.90, 0.70), _payload(0.90, 0.80), max_recall_drop=0.03, max_mrr_drop=0.03)
    assert not result.passed
    assert any("MRR@10" in item for item in result.failures)


def test_load_baseline_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_baseline(tmp_path / "missing.json")


def test_load_baseline_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(_payload(1.0, 1.0)), encoding="utf-8")
    loaded = load_baseline(path)
    assert loaded["modes"]["hybrid"]["metrics"]["recall_at_5"] == 1.0


def test_markdown_labels_published_numbers() -> None:
    text = render_markdown(
        {
            "commit": "abc",
            "seed": 13,
            "embedding_model": "BAAI/bge-m3",
            "reranker_model": "BAAI/bge-reranker-base",
            "vector_backend": "chroma",
            "environment": {"python": "3.12", "platform": "linux", "cpu": "cpu", "vcpu_count": 4, "ram_gb": 16},
            "dataset": {
                "name": "scifact",
                "split": "test",
                "doc_count": 1,
                "query_count": 1,
                "license": {"claims": "CC BY 4.0", "abstracts": "ODC-By 1.0", "upstream_license": "https://example"},
            },
            "modes": {
                "hybrid": {
                    "metrics": {"recall_at_5": 0.5, "recall_at_10": 0.6, "mrr_at_10": 0.4, "ndcg_at_10": 0.45},
                    "latency_ms": {"p50": 12.0, "p95": 20.0},
                }
            },
            "cost": {"chunk_count": 1, "ingest_seconds": 1.0, "storage_gb": 0.01, "assumptions": "stated"},
            "limitations": ["example"],
        }
    )
    assert "Published reference numbers (not run here)" in text
    assert "0.665" in text
    assert "hybrid" in text
