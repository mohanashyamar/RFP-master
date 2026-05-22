"""Plugin discovery registers local_rag.llm_providers entry points."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.plugins.discovery import load_plugins
from local_rag.plugins.registry import clear_registries_for_tests, get_llm_provider_registry


def test_load_plugins_registers_llm_providers() -> None:
    clear_registries_for_tests()

    class FakeLlm:
        pass

    ep = MagicMock()
    ep.name = "fake"
    ep.load.return_value = FakeLlm

    def _fake_entry_points(*, group: str):
        if group == "local_rag.llm_providers":
            return (ep,)
        return ()

    with patch("importlib.metadata.entry_points", side_effect=_fake_entry_points):
        load_plugins()

    assert get_llm_provider_registry()["fake"] is FakeLlm
