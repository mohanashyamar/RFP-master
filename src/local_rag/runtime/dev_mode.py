"""Shared LOCAL_RAG_DEV_MODE detection for API and framework surfaces."""

from __future__ import annotations

from local_rag.runtime.security_flags import get_runtime_security_flags

def is_dev_mode() -> bool:
    return get_runtime_security_flags().dev_mode
