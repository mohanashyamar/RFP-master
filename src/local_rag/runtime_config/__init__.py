"""Layered configuration resolver (submodules; use ``local_rag.config`` at runtime)."""

from local_rag.runtime_config.resolver import (
    get_runtime_config,
    project_root,
    reload_from_env,
    reload_runtime_config,
)
from local_rag.runtime_config.state import (
    get_active_manifest,
    get_request_manifest,
    push_request_manifest,
    request_manifest_context,
    reset_request_manifest,
    set_active_manifest,
)

__all__ = [
    "get_active_manifest",
    "get_request_manifest",
    "get_runtime_config",
    "project_root",
    "push_request_manifest",
    "reload_from_env",
    "reload_runtime_config",
    "request_manifest_context",
    "reset_request_manifest",
    "set_active_manifest",
]
