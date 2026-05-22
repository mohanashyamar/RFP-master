"""Local CrossEncoder rerank respects RERANKER_MICRO_BATCH_SIZE."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag import reranker as reranker_mod


def test_cross_encoder_rerank_uses_micro_batches(monkeypatch) -> None:
    monkeypatch.setattr(reranker_mod, "_ce_failed", False)
    monkeypatch.setattr(reranker_mod, "_ce_model", None)
    monkeypatch.setattr(reranker_mod.config, "RERANKER_MICRO_BATCH_SIZE", 2)

    predict_calls: list[int] = []

    class _FakeModel:
        def predict(self, pairs: list) -> list[float]:
            predict_calls.append(len(pairs))
            return [0.5] * len(pairs)

    monkeypatch.setattr(reranker_mod, "_ce_model", _FakeModel())

    item = MagicMock()
    item.rerank_text = "passage"
    item.document = "passage"
    results = [item, item, item, item, item]

    reranker_mod._cross_encoder_local_rerank("query", results, top_n=5, instruction="")
    assert predict_calls == [2, 2, 1]
