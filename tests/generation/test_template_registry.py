"""Prompt template registry."""

from __future__ import annotations

from pathlib import Path

import yaml

from local_rag.generation.template_registry import get_template_registry


def test_builtin_general_qa_exists() -> None:
    registry = get_template_registry()
    item = registry.get("general-qa")
    assert item is not None
    assert item.is_builtin
    assert "helpful assistant" in item.answer_system.lower()


def test_example_proposal_response_template_file() -> None:
    path = (
        Path(__file__).resolve().parents[2]
        / "apps"
        / "examples"
        / "proposals"
        / "templates"
        / "proposal-response.yaml"
    )
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert raw["id"] == "proposal-response"
    assert raw["domain"] == "proposals"
    assert raw["is_builtin"] is False
    text = str(raw["answer_system"]).lower()
    assert "expert proposal writer" in text
    assert "anti-hallucination" in text
    assert "information not found in knowledge base" in text
    assert "human approval required" in text
