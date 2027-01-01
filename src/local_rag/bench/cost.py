"""Estimate indexing cost per 1M chunks from measured time and storage."""

from __future__ import annotations

from pathlib import Path


# Documented planning assumptions — not a vendor quote.
DEFAULT_USD_PER_VCPU_HOUR = 0.042
DEFAULT_USD_PER_GB_MONTH = 0.08


def directory_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            total += child.stat().st_size
    return total


def estimate_cost_per_million_chunks(
    *,
    chunk_count: int,
    ingest_seconds: float,
    storage_bytes: int,
    vcpu_count: int,
    usd_per_vcpu_hour: float = DEFAULT_USD_PER_VCPU_HOUR,
    usd_per_gb_month: float = DEFAULT_USD_PER_GB_MONTH,
) -> dict[str, float | int | str]:
    chunks = max(1, int(chunk_count))
    scale = 1_000_000 / chunks
    vcpus = max(1, int(vcpu_count))
    compute_usd = (float(ingest_seconds) / 3600.0) * vcpus * float(usd_per_vcpu_hour) * scale
    storage_gb = float(storage_bytes) / (1024.0 ** 3)
    storage_usd_month = storage_gb * float(usd_per_gb_month) * scale
    return {
        "chunk_count": chunks,
        "ingest_seconds": float(ingest_seconds),
        "storage_bytes": int(storage_bytes),
        "storage_gb": storage_gb,
        "vcpu_count": vcpus,
        "usd_per_vcpu_hour": float(usd_per_vcpu_hour),
        "usd_per_gb_month": float(usd_per_gb_month),
        "compute_usd_per_million_chunks": compute_usd,
        "storage_usd_per_million_chunks_month": storage_usd_month,
        "total_usd_per_million_chunks_first_month": compute_usd + storage_usd_month,
        "assumptions": (
            "Compute uses measured ingest wall time × host vCPU count × "
            f"${usd_per_vcpu_hour:.3f}/vCPU-hour. Storage uses measured index bytes × "
            f"${usd_per_gb_month:.2f}/GB-month. Rates are planning assumptions, not a cloud invoice. "
            "Query-time embedding cost is excluded from this indexing figure."
        ),
    }
