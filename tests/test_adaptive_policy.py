"""Adaptive activation policy tests."""

from __future__ import annotations

import pytest

from local_rag.retrieval.adaptive_policy import (
    grounding_check_active,
    ingest_queue_active,
    is_borderline_miss,
    parse_adaptive_mode_env,
    query_cache_active,
    resolve_chunker_strategy,
    resolve_mode,
    should_apply_query_routing,
    should_log_no_match_forensics,
    should_run_multi_hop,
    should_run_rescue,
    should_write_retrieval_audit,
)


def test_resolve_mode_legacy_bool_strings() -> None:
    assert resolve_mode("1") == "on"
    assert resolve_mode("0") == "off"
    assert resolve_mode(None, default="auto") == "auto"


def test_parse_adaptive_mode_prefers_mode_env() -> None:
    assert parse_adaptive_mode_env("off", "1", default="auto") == "off"
    assert parse_adaptive_mode_env(None, "1", default="auto") == "on"


def test_should_apply_query_routing_auto_skips_general() -> None:
    assert should_apply_query_routing("auto", "general") is False
    assert should_apply_query_routing("auto", "list") is True
    assert should_apply_query_routing("off", "list") is False
    assert should_apply_query_routing("on", "general") is True


def test_should_run_multi_hop_auto_requires_two_subqueries() -> None:
    assert should_run_multi_hop("auto", subquery_count=2, query="a and b") is True
    assert should_run_multi_hop("auto", subquery_count=1, query="a and b") is False
    assert should_run_multi_hop("off", subquery_count=3, query="a and b") is False


def test_should_run_multi_hop_on_low_confidence_with_hint() -> None:
    assert should_run_multi_hop(
        "on",
        subquery_count=1,
        status="no_match",
        query="policy and controls",
    ) is True


def test_query_cache_auto_is_active() -> None:
    assert query_cache_active("auto") is True
    assert query_cache_active("off") is False


def test_grounding_check_auto_requires_llm() -> None:
    assert grounding_check_active("auto", llm_configured=False) is False
    assert grounding_check_active("auto", llm_configured=True) is True
    assert grounding_check_active("on", llm_configured=False) is True


def test_resolve_chunker_strategy_auto_picks_semantic_for_long_text() -> None:
    assert resolve_chunker_strategy("auto", text_length=100, chunk_size_tokens=512) == "recursive"
    assert resolve_chunker_strategy("auto", text_length=5000, chunk_size_tokens=512) == "semantic"


def test_is_borderline_miss() -> None:
    assert is_borderline_miss(
        status="no_match",
        top_score=0.43,
        threshold=0.45,
        confidence_margin=0.05,
        has_candidates=True,
    ) is True
    assert is_borderline_miss(
        status="no_match",
        top_score=0.30,
        threshold=0.45,
        confidence_margin=0.05,
        has_candidates=True,
    ) is False
    assert is_borderline_miss(
        status="ok",
        top_score=0.43,
        threshold=0.45,
        confidence_margin=0.05,
        has_candidates=True,
    ) is False


def test_should_run_rescue_auto_borderline_only() -> None:
    assert should_run_rescue(
        "auto",
        status="no_match",
        top_score=0.43,
        threshold=0.45,
        confidence_margin=0.05,
        has_candidates=True,
    ) is True
    assert should_run_rescue(
        "auto",
        status="no_match",
        top_score=0.20,
        threshold=0.45,
        confidence_margin=0.05,
        has_candidates=True,
    ) is False
    assert should_run_rescue(
        "on",
        status="no_match",
        top_score=0.20,
        threshold=0.45,
        confidence_margin=0.05,
        has_candidates=True,
    ) is True
    assert should_run_rescue(
        "off",
        status="no_match",
        top_score=0.43,
        threshold=0.45,
        confidence_margin=0.05,
        has_candidates=True,
    ) is False


def test_should_write_retrieval_audit_auto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CONFIG_PROFILE", raising=False)
    monkeypatch.delenv("SMARTD_DEPLOY_PROFILE", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert should_write_retrieval_audit("auto") is False
    monkeypatch.setenv("CONFIG_PROFILE", "production")
    assert should_write_retrieval_audit("auto") is True
    monkeypatch.setenv("CONFIG_PROFILE", "dev")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4317")
    assert should_write_retrieval_audit("auto") is True
    assert should_write_retrieval_audit("off") is False
    assert should_write_retrieval_audit("on") is True


def test_ingest_queue_active_auto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert ingest_queue_active("auto") is False
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    assert ingest_queue_active("auto") is True
    assert ingest_queue_active("off") is False
    assert ingest_queue_active("on") is True


def test_should_log_no_match_forensics_auto() -> None:
    assert should_log_no_match_forensics(
        "auto",
        status="no_match",
        log_redaction_enabled=False,
    ) is True
    assert should_log_no_match_forensics(
        "auto",
        status="ok",
        log_redaction_enabled=False,
    ) is False
    assert should_log_no_match_forensics(
        "on",
        status="ok",
        log_redaction_enabled=False,
    ) is True
    assert should_log_no_match_forensics(
        "auto",
        status="no_match",
        log_redaction_enabled=True,
    ) is False


def test_manifest_tier_a_adaptive_env_updates() -> None:
    from local_rag.project.loader import (
        _ingest_env_updates,
        _retrieval_env_updates,
        _security_env_updates,
    )

    retrieval_updates = _retrieval_env_updates({
        "adaptive": {
            "rescue": "off",
            "no_match_forensics": "on",
        },
    })
    security_updates = _security_env_updates({
        "adaptive": {"retrieval_audit": "on"},
    })
    ingest_updates = _ingest_env_updates({
        "adaptive": {"queue": "auto"},
    })
    assert retrieval_updates["RESCUE_MODE"] == "off"
    assert retrieval_updates["NO_MATCH_FORENSICS_MODE"] == "on"
    assert security_updates["RETRIEVAL_AUDIT_MODE"] == "on"
    assert ingest_updates["INGEST_QUEUE_MODE"] == "auto"
