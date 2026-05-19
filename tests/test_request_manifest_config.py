"""Per-request manifest overrides active manifest in resolver merge."""

from __future__ import annotations

from local_rag.project.manifest import new_project_manifest
from local_rag.runtime_config.resolver import build_effective_values
from local_rag.runtime_config.state import (
    request_manifest_context,
    set_active_manifest,
)


def test_request_manifest_overrides_active() -> None:
    active = new_project_manifest("active-kb", display_name="Active")
    active.index["collection"] = "active_col"
    request = new_project_manifest("request-kb", display_name="Request")
    request.index["collection"] = "request_col"
    set_active_manifest(active)
    try:
        with request_manifest_context(request):
            values = build_effective_values()
        assert values["COLLECTION_NAME"] == "request_col"
        after = build_effective_values()
        assert after["COLLECTION_NAME"] == "active_col"
    finally:
        set_active_manifest(None)
