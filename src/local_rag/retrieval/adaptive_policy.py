"""Tri-state adaptive activation policies for retrieval and ingest features."""

from __future__ import annotations

import os
import re
from typing import Literal

from local_rag.retrieval.query_routing import QueryRoute

AdaptiveMode = Literal["auto", "on", "off"]
VALID_MODES: frozenset[str] = frozenset({"auto", "on", "off"})

_COMPOUND_AND = re.compile(r"\s+and\s+", re.I)


def _contains_compound_delimiter(text: str) -> bool:
    if _COMPOUND_AND.search(text):
        return True
    return ";" in text or "? " in text


_CHARS_PER_TOKEN = 4
_PRODUCTION_PROFILES = frozenset({"production", "enterprise"})


def resolve_mode(raw: str | bool | None, *, default: str = "auto") -> str:
    """Normalize ``auto|on|off`` or legacy boolean-ish strings."""
    if raw is None:
        return default if default in VALID_MODES else "auto"
    if isinstance(raw, bool):
        return "on" if raw else "off"
    text = str(raw).strip().lower()
    if text in VALID_MODES:
        return text
    if text in {"1", "true", "yes", "enabled"}:
        return "on"
    if text in {"0", "false", "no", "disabled"}:
        return "off"
    if text in {"recursive", "semantic"}:
        return text
    return default if default in VALID_MODES else "auto"


def parse_adaptive_mode_env(
    mode_value: str | None,
    legacy_enabled_value: str | None,
    *,
    default: str = "auto",
) -> str:
    """Prefer explicit ``*_MODE`` env; fall back to legacy ``*_ENABLED`` bool."""
    if mode_value is not None and str(mode_value).strip():
        return resolve_mode(mode_value, default=default)
    if legacy_enabled_value is not None and str(legacy_enabled_value).strip():
        return resolve_mode(legacy_enabled_value, default=default)
    return default


def should_classify_query_route(mode: str) -> bool:
    return resolve_mode(mode) != "off"


def should_apply_query_routing(mode: str, route: QueryRoute) -> bool:
    normalized = resolve_mode(mode)
    if normalized == "off":
        return False
    if normalized == "on":
        return True
    return route != "general"


def has_compound_hint(query: str) -> bool:
    return _contains_compound_delimiter(query or "")


def should_run_multi_hop(
    mode: str,
    *,
    subquery_count: int,
    status: str = "ok",
    query: str = "",
) -> bool:
    normalized = resolve_mode(mode)
    if normalized == "off":
        return False
    if subquery_count >= 2:
        return True
    if normalized == "on" and status != "ok" and has_compound_hint(query) and subquery_count >= 1:
        return True
    return False


def query_cache_active(mode: str) -> bool:
    return resolve_mode(mode) != "off"


def grounding_check_active(mode: str, *, llm_configured: bool) -> bool:
    normalized = resolve_mode(mode)
    if normalized == "off":
        return False
    if normalized == "on":
        return True
    return llm_configured


def resolve_chunker_strategy(
    mode: str,
    *,
    text_length: int,
    chunk_size_tokens: int,
) -> str:
    normalized = resolve_mode(mode, default="auto")
    if normalized == "semantic":
        return "semantic"
    if normalized == "recursive":
        return "recursive"
    threshold = max(512, chunk_size_tokens * _CHARS_PER_TOKEN * 2)
    if text_length >= threshold:
        return "semantic"
    return "recursive"


def is_borderline_miss(
    *,
    status: str,
    top_score: float,
    threshold: float,
    confidence_margin: float,
    has_candidates: bool,
) -> bool:
    if status == "ok" or not has_candidates or top_score <= 0:
        return False
    floor = max(0.0, threshold - confidence_margin)
    return floor <= top_score < threshold


def should_run_rescue(
    mode: str,
    *,
    status: str,
    top_score: float,
    threshold: float,
    confidence_margin: float,
    has_candidates: bool,
) -> bool:
    normalized = resolve_mode(mode)
    if normalized == "off" or status == "ok":
        return False
    if normalized == "on":
        return True
    return is_borderline_miss(
        status=status,
        top_score=top_score,
        threshold=threshold,
        confidence_margin=confidence_margin,
        has_candidates=has_candidates,
    )


def should_write_retrieval_audit(mode: str) -> bool:
    normalized = resolve_mode(mode)
    if normalized == "off":
        return False
    if normalized == "on":
        return True
    profile = os.getenv("CONFIG_PROFILE", "").strip().lower()
    deploy = os.getenv("SMARTD_DEPLOY_PROFILE", "").strip().lower()
    if profile in _PRODUCTION_PROFILES or deploy in _PRODUCTION_PROFILES:
        return True
    return bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip())


def ingest_queue_active(mode: str) -> bool:
    normalized = resolve_mode(mode)
    if normalized == "off":
        return False
    if normalized == "on":
        return True
    return bool(os.getenv("REDIS_URL", "").strip())


def should_log_no_match_forensics(
    mode: str,
    *,
    status: str,
    log_redaction_enabled: bool,
) -> bool:
    if log_redaction_enabled:
        return False
    normalized = resolve_mode(mode)
    if normalized == "off":
        return False
    if normalized == "on":
        return True
    return status == "no_match"
