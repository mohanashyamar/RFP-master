"""Organization-level ingest index quotas (kernel — no API imports)."""

from __future__ import annotations

from local_rag.ingest.limits_env import ingest_org_chunk_quota

__all__ = [
    "assert_org_chunk_quota_headroom",
    "ingest_org_chunk_quota",
    "org_indexed_chunk_count",
]


def org_indexed_chunk_count(org_id: str) -> int:
    from local_rag.org.chunk_stats import org_chunk_stats

    stats = org_chunk_stats(org_id)
    return int(stats.get("chunk_count", 0) or 0)


def assert_org_chunk_quota_headroom(*, org_id: str | None, additional_chunks: int) -> None:
    quota = ingest_org_chunk_quota(org_id)
    if quota <= 0 or additional_chunks <= 0:
        return
    oid = (org_id or "").strip()
    if not oid:
        return
    current = org_indexed_chunk_count(oid)
    if current + additional_chunks > quota:
        raise RuntimeError(
            f"Organization chunk quota exceeded ({current + additional_chunks}/{quota}). "
            "Delete indexed content or raise INGEST_ORG_CHUNK_QUOTA."
        )
