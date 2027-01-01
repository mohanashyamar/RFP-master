"""Cost estimator uses measured time and storage with stated assumptions."""

from local_rag.bench.cost import estimate_cost_per_million_chunks


def test_cost_scales_linearly_with_chunk_count() -> None:
    one = estimate_cost_per_million_chunks(
        chunk_count=1000,
        ingest_seconds=3600,
        storage_bytes=1024 ** 3,
        vcpu_count=1,
        usd_per_vcpu_hour=1.0,
        usd_per_gb_month=1.0,
    )
    assert abs(one["compute_usd_per_million_chunks"] - 1000.0) < 1e-9
    assert abs(one["storage_usd_per_million_chunks_month"] - 1000.0) < 1e-9
    assert "planning assumptions" in str(one["assumptions"])
