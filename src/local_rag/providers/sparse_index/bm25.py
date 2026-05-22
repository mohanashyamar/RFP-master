"""BM25 sidecar rebuild facade (delegates to kernel index operations)."""

from __future__ import annotations


def rebuild_sparse_index() -> None:
    from local_rag.index import operations as index_ops

    index_ops.rebuild_sparse_index()
