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
    try:
        from local_rag.retrieval.adaptive_policy import should_log_no_match_forensics
        from local_rag.runtime_config.access import active_rag_config

        return should_log_no_match_forensics(
            active_rag_config().retrieval.no_match_forensics_mode,
            status="no_match",
            log_redaction_enabled=False,
        )
    except Exception:
        legacy = getattr(config, "RETRIEVAL_LOG_NO_MATCH_CANDIDATES", False)
        explicit = os.getenv("NO_MATCH_FORENSICS_MODE", "").strip()
        if explicit:
            from local_rag.retrieval.adaptive_policy import should_log_no_match_forensics

            return should_log_no_match_forensics(
                explicit,
                status="no_match",
                log_redaction_enabled=False,
            )
        return bool(legacy)
