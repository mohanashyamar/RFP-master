"""Tests for collection-aware rerank instruction resolution."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.prompt.rerank import resolve_rerank_instruction


def test_resolve_rerank_uses_collection_override() -> None:
    collection = MagicMock()
    collection.rerank_instruction = "Focus on contract clauses."
    with patch("local_rag.db.org_prompt_config_store.get_org_prompt_config", return_value=None):
        with patch(
            "local_rag.db.org_collection_prompts_store.get_org_collection_prompt",
            return_value=collection,
        ):
            actual = resolve_rerank_instruction(
                org_id="acme",
                corpus_type="rfp",
                project_instruction="Default project instruction.",
            )
    assert actual == "Focus on contract clauses."


def test_resolve_rerank_falls_back_to_project_instruction() -> None:
    with patch("local_rag.db.org_prompt_config_store.get_org_prompt_config", return_value=None):
        with patch("local_rag.db.org_collection_prompts_store.get_org_collection_prompt", return_value=None):
            actual = resolve_rerank_instruction(
                org_id="acme",
                corpus_type="rfp",
                project_instruction="Project rerank text.",
            )
    assert actual == "Project rerank text."
