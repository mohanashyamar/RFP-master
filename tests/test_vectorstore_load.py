"""Regression tests for vectorstore load imports."""

from __future__ import annotations


def test_hf_model_kwargs_imported_in_vectorstore() -> None:
    """vectorstore must import hf_model_kwargs (startup NameError regression)."""
    from local_rag.inference.hf_offline import hf_model_kwargs as expected
    from local_rag import vectorstore

    assert vectorstore.hf_model_kwargs is expected
