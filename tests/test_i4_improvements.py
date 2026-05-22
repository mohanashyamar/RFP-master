"""I4 slice — lightweight unit tests (no HF model load)."""

from __future__ import annotations

import time
from collections import OrderedDict
from unittest.mock import MagicMock, patch

import pytest

from local_rag.generation import cache as gen_cache
from local_rag.generation.prompts import _safe_project_id
from local_rag.providers.reranker.cross_encoder import CrossEncoderReranker
from local_rag.retrieval_audit import _maybe_rotate_audit_log


def test_generation_cache_evicts_oldest(monkeypatch) -> None:
    gen_cache._pipeline_cache.clear()
    monkeypatch.setattr(gen_cache, "_CACHE_MAX_SIZE", 2)
    gen_cache._cache_put(("a", "t1"), MagicMock())
    gen_cache._cache_put(("b", "t1"), MagicMock())
    gen_cache._cache_put(("c", "t1"), MagicMock())
    assert len(gen_cache._pipeline_cache) == 2
    assert ("a", "t1") not in gen_cache._pipeline_cache
    gen_cache._pipeline_cache.clear()


def test_safe_project_id_rejects_traversal() -> None:
    with pytest.raises(ValueError, match="Invalid project_id"):
        _safe_project_id("../../etc")


def test_cross_encoder_is_ready_when_model_loaded() -> None:
    import local_rag.reranker as reranker_mod

    with patch.object(reranker_mod, "_ce_failed", False), patch.object(
        reranker_mod, "_ce_model", object()
    ):
        assert CrossEncoderReranker().is_ready() is True
    with patch.object(reranker_mod, "_ce_failed", True), patch.object(
        reranker_mod, "_ce_model", None
    ):
        assert CrossEncoderReranker().is_ready() is False


def test_audit_rotation_throttled(monkeypatch) -> None:
    import local_rag.retrieval_audit as audit_mod

    calls: list[int] = []

    def fake_rotate(**kwargs):
        calls.append(1)
        return False

    monkeypatch.setattr(audit_mod, "rotate_retrieval_audit_log", fake_rotate)
    audit_mod._last_rotation_check = 0.0
    audit_mod._ROTATION_CHECK_INTERVAL_S = 60.0
    audit_mod._maybe_rotate_audit_log()
    audit_mod._maybe_rotate_audit_log()
    assert len(calls) == 1


def test_config_builder_merges_retrieval_preset(tmp_path) -> None:
    from local_rag.core.config_builder import from_values

    cfg = from_values({"RETRIEVAL_PRESET": "recommended"}, project_root=tmp_path)
    assert cfg.models.embedding_model == "BAAI/bge-small-en-v1.5"


def test_compile_xml_context_uses_default_profile() -> None:
    from local_rag.formatting.xml_delimited import compile_xml_context

    out = compile_xml_context([], profile_id="default")
    assert "reference_materials" in out
