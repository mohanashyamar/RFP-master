"""Phase C ingest start reliability and abuse controls."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import HTTPException

from api.jobs.ingest_queue import (
    clear_ingest_idempotency,
    get_ingest_idempotency_job_id,
    request_ingest_cancel,
    set_ingest_cancel_requested,
    set_ingest_idempotency,
    try_acquire_org_concurrency,
    try_reserve_ingest_namespace,
    unregister_org_active_job,
)
from api.services.ingest_start import (
    check_ingest_start_rate_limit,
    enforce_staged_start_limits,
)
from local_rag.security.rate_limit.policy import RateLimitPolicyKind
from local_rag.security.rate_limit.service import check_rate_limit


def test_enforce_staged_start_limits_rejects_too_many_files(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("INGEST_MAX_FILES_PER_START", "2")
    staged = [str(tmp_path / f"f{i}.txt") for i in range(3)]
    for path in staged:
        Path(path).write_text("x", encoding="utf-8")
    with pytest.raises(HTTPException) as exc:
        enforce_staged_start_limits(staged)
    assert exc.value.status_code == 400
    assert "Too many staged files" in exc.value.detail


def test_enforce_staged_start_limits_rejects_oversized_payload(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("INGEST_MAX_STAGED_BYTES", "10")
    path = tmp_path / "big.txt"
    path.write_bytes(b"x" * 20)
    with pytest.raises(HTTPException) as exc:
        enforce_staged_start_limits([str(path)])
    assert exc.value.status_code == 400
    assert "too large" in exc.value.detail.lower()


def test_ingest_start_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INGEST_START_RATE_LIMIT_ENABLED", "1")
    monkeypatch.setenv("INGEST_START_RATE_LIMIT_PER_MINUTE", "1")
    check_ingest_start_rate_limit(org_id="org-a", project_id="lib-a")
    with pytest.raises(HTTPException) as exc:
        check_ingest_start_rate_limit(org_id="org-a", project_id="lib-a")
    assert exc.value.status_code == 429


def test_org_concurrency_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert try_acquire_org_concurrency("org-a", "lib-1", 1) is True
    assert try_acquire_org_concurrency("org-a", "lib-2", 1) is False
    unregister_org_active_job("org-a", "lib-1")
    assert try_acquire_org_concurrency("org-a", "lib-2", 1) is True
    unregister_org_active_job("org-a", "lib-2")


def test_idempotency_memory_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    storage_key = "org-a:lib-a:abc"
    set_ingest_idempotency(storage_key, "job-123", ttl_seconds=3600)
    assert get_ingest_idempotency_job_id(storage_key) == "job-123"
    clear_ingest_idempotency(storage_key)
    assert get_ingest_idempotency_job_id(storage_key) is None


def test_try_reserve_ingest_namespace_without_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    first = try_reserve_ingest_namespace("lib-a", org_id="org-a")
    assert first is not None
    second = try_reserve_ingest_namespace("lib-a", org_id="org-a")
    assert second is None


def test_request_ingest_cancel_local_running_job(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    from api.ingest_jobs import job_store

    job, _lock = job_store.namespace("lib-a")
    job.update(running=True, status="running")
    set_ingest_cancel_requested("lib-a")
    assert request_ingest_cancel("lib-a") == "cancelling"


def test_ingest_start_rate_limit_policy_kind() -> None:
    from local_rag.security.rate_limit.policy import policy_for_kind

    policy = policy_for_kind(RateLimitPolicyKind.INGEST_START)
    assert policy.kind == RateLimitPolicyKind.INGEST_START


def test_ingest_limit_env_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.ingest.limits_env import (
        DEFAULT_PARSE_MAX_FILE_BYTES,
        DEFAULT_PARSE_MAX_SECTION_BYTES,
        ingest_org_chunk_quota,
        max_parsed_file_bytes,
        max_parsed_section_bytes,
        validate_ingest_limit_configuration,
    )

    monkeypatch.delenv("INGEST_ORG_CHUNK_QUOTA", raising=False)
    monkeypatch.delenv("INGEST_PARSE_MAX_SECTION_BYTES", raising=False)
    monkeypatch.delenv("INGEST_PARSE_MAX_FILE_BYTES", raising=False)
    assert ingest_org_chunk_quota() == 0
    assert max_parsed_section_bytes() == DEFAULT_PARSE_MAX_SECTION_BYTES
    assert max_parsed_file_bytes() == DEFAULT_PARSE_MAX_FILE_BYTES
    assert validate_ingest_limit_configuration() == []


def test_ingest_limit_env_rejects_file_below_section(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.ingest.limits_env import enforce_ingest_limit_configuration

    monkeypatch.setenv("INGEST_PARSE_MAX_SECTION_BYTES", "1048576")
    monkeypatch.setenv("INGEST_PARSE_MAX_FILE_BYTES", "512000")
    with pytest.raises(RuntimeError, match="INGEST_PARSE_MAX_FILE_BYTES"):
        enforce_ingest_limit_configuration()
