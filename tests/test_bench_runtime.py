"""Bench playground runtime isolation."""

from __future__ import annotations

from pathlib import Path

from local_rag.bench.context import bench_runtime_context, is_bench_runtime
from local_rag.bench.paths import BENCH_COLLECTION_NAME, BENCH_VECTOR_DB_REL
from local_rag.runtime_config.resolver import build_effective_values, reload_runtime_config


def test_bench_runtime_overrides_paths() -> None:
    reload_runtime_config()
    product = build_effective_values()
    assert not is_bench_runtime()
    with bench_runtime_context():
        assert is_bench_runtime()
        bench = build_effective_values()
        assert bench["VECTOR_DB_PATH"] == BENCH_VECTOR_DB_REL
        assert bench["COLLECTION_NAME"] == BENCH_COLLECTION_NAME
    reload_runtime_config()
    after = build_effective_values()
    assert after["VECTOR_DB_PATH"] == product["VECTOR_DB_PATH"]
