"""Frozen RAGConfig cannot be mutated."""

from __future__ import annotations

import dataclasses
import pytest

from local_rag.core.config_builder import from_values
from local_rag.config import PROJECT_ROOT


def test_rag_config_is_frozen() -> None:
    cfg = from_values({"COLLECTION_NAME": "test_kb"}, PROJECT_ROOT)
    with pytest.raises(dataclasses.FrozenInstanceError):
        cfg.storage.collection_name = "other"  # type: ignore[misc]
