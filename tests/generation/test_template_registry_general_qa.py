"""Missing general-qa falls back to the platform default prompts."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.generation.template_registry import resolve_generation_prompts


def test_missing_general_qa_falls_back_to_platform_defaults() -> None:
    with patch(
        "local_rag.generation.template_registry.get_template_registry"
    ) as registry_mock:
        registry = registry_mock.return_value
        registry.get.return_value = None
        answer, user = resolve_generation_prompts({"template_id": "general-qa", "prompts": {}})
    assert answer
    assert user
    registry.get.assert_called()
