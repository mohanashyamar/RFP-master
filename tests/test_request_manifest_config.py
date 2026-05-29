"""Per-request manifest drives resolver merge without global fallback."""

from __future__ import annotations

from local_rag.project.manifest import new_project_manifest
from local_rag.runtime_config.resolver import build_effective_values
from local_rag.runtime_config.state import (
    request_manifest_context,
)


def test_request_manifest_applies_only_inside_scope(monkeypatch) -> None:
    request = new_project_manifest("request-kb", display_name="Request")
    request.index["collection"] = "request_col"
    monkeypatch.setattr(
        "local_rag.project.loader.manifest_to_env_updates",
        lambda _manifest: {"COLLECTION_NAME": "request_col"},
    )
    baseline = build_effective_values()["COLLECTION_NAME"]
    with request_manifest_context(request):
        values = build_effective_values()
    assert values["COLLECTION_NAME"] == "request_col"
    after = build_effective_values()
    assert after["COLLECTION_NAME"] == baseline
