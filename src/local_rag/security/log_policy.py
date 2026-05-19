"""
core/security/log_policy.py
---------------------------
Production logging policy: redact queries and disable passage snippets in app.log.
"""

from __future__ import annotations

import hashlib
import os

from local_rag import config


def is_log_redaction_enabled() -> bool:
    raw = getattr(config, "MCP_LOG_REDACT", None)
    if raw is None:
        raw = os.getenv("MCP_LOG_REDACT", "true")
    return str(raw).strip().lower() in ("1", "true", "yes")


def hash_for_log(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def format_query_for_log(query: str) -> str:
    if not is_log_redaction_enabled():
        return query
    if not query:
        return ""
    return f"sha256_16={hash_for_log(query)}"


def should_log_no_match_snippets() -> bool:
    if is_log_redaction_enabled():
        return False
    return bool(getattr(config, "RETRIEVAL_LOG_NO_MATCH_CANDIDATES", False))
