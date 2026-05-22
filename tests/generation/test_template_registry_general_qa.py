"""Template registry fails clearly when general-qa is missing."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from local_rag.generation.template_registry import resolve_generation_prompts


def test_missing_general_qa_raises_runtime_error() -> None:
    with patch(
        "local_rag.generation.template_registry.get_template_registry"
    ) as registry_mock:
        registry = registry_mock.return_value
        registry.get.return_value = None
        with pytest.raises(RuntimeError, match="general-qa"):
            resolve_generation_prompts({"template_id": "", "prompts": {}})
