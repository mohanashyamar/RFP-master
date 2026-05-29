"""Prompt template registry."""

from __future__ import annotations

from local_rag.generation.template_registry import get_template_registry


def test_builtin_general_qa_exists() -> None:
    registry = get_template_registry()
    item = registry.get("general-qa")
    assert item is not None
    assert item.is_builtin
    assert "helpful assistant" in item.answer_system.lower()


def test_builtin_rfp_response_exists() -> None:
    registry = get_template_registry()
    item = registry.get("rfp-response")
    assert item is not None
    assert item.domain == "rfp"
    text = item.answer_system.lower()
    assert "expert rfp proposal writer" in text
    assert "anti-hallucination" in text
    assert "information not found in knowledge base" in text
    assert "human approval required" in text
