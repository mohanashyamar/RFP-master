"""Stable public API exports."""

from __future__ import annotations

import local_rag


def test_public_api_surface() -> None:
    for name in local_rag.__all__:
        assert hasattr(local_rag, name), f"missing export: {name}"
    assert local_rag.__version__ == "0.2.0"
    assert local_rag.GenerationPipeline is not None
    assert local_rag.OrgIsolationError is not None
