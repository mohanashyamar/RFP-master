"""Model compatibility engine for KB projects."""

from local_rag.compatibility.probe import ProbeResult, probe_model
from local_rag.compatibility.stacks import (
    apply_stack_to_manifest_slice,
    default_stack_id,
    get_search_stack,
    list_stacks_for_ui,
    load_search_stacks,
)
from local_rag.compatibility.types import CompatibilityIssue, IndexFingerprint, UserStatus
from local_rag.compatibility.validator import resolve_user_status, validate_project

__all__ = [
    "CompatibilityIssue",
    "IndexFingerprint",
    "ProbeResult",
    "UserStatus",
    "apply_stack_to_manifest_slice",
    "default_stack_id",
    "get_search_stack",
    "list_stacks_for_ui",
    "load_search_stacks",
    "probe_model",
    "resolve_user_status",
    "validate_project",
]
