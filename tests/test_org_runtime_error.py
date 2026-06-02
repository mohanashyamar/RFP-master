"""OrgRegistry runtime_error tracking."""

from __future__ import annotations

from local_rag.org_registry import get_org_registry


def test_runtime_error_round_trip() -> None:
    import local_rag.org_registry as mod

    mod._org_registry = None
    registry = get_org_registry()
    assert registry.get_runtime_error("org-x") is None
    registry.set_runtime_error("org-x", "dimension mismatch")
    assert registry.get_runtime_error("org-x") == "dimension mismatch"
    registry.clear_runtime_error("org-x")
    assert registry.get_runtime_error("org-x") is None
