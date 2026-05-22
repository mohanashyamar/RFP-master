"""Legacy vectorstore.db access emits DeprecationWarning."""

from __future__ import annotations

import warnings

import pytest


def test_vectorstore_db_deprecated() -> None:
    from local_rag import vectorstore
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        getattr(vectorstore.db, "is_ready")
    assert any(
        issubclass(w.category, DeprecationWarning) for w in caught
    )
