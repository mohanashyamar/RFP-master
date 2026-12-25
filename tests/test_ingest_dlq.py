"""Dead-letter queue behavior for ingest jobs."""

from __future__ import annotations

import json
import os
from unittest.mock import patch

import pytest

from api.jobs.ingest_queue import (
    INGEST_DLQ_KEY,
    INGEST_QUEUE_KEY,
    IngestJobRecord,
    handle_ingest_job_failure,
    ingest_max_attempts,
    list_dlq_entries,
    requeue_dlq_job,
)


class _FakeRedis:
    def __init__(self) -> None:
        self.lists: dict[str, list[str]] = {}
        self.sets: dict[str, set[str]] = {}
        self.kv: dict[str, str] = {}

    def lpush(self, key: str, value: str) -> None:
        self.lists.setdefault(key, []).insert(0, value)

    def llen(self, key: str) -> int:
        return len(self.lists.get(key, []))

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        items = self.lists.get(key, [])
        if end < 0:
            end = len(items) + end
        return items[start : end + 1]

    def lrem(self, key: str, count: int, value: str) -> int:
        items = self.lists.get(key, [])
        removed = 0
        for _ in range(abs(count)):
            try:
                items.remove(value)
                removed += 1
            except ValueError:
                break
        return removed

    def sadd(self, key: str, member: str) -> None:
        self.sets.setdefault(key, set()).add(member)

    def set(self, key: str, value: str) -> None:
        self.kv[key] = value

    def get(self, key: str) -> str | None:
        return self.kv.get(key)

    def scan_iter(self, match: str = "*", count: int = 50):
        prefix = match[:-1] if match.endswith("*") else match
        for key in list(self.lists) + list(self.kv):
            if key.startswith(prefix):
                yield key


def _store_record(fake: _FakeRedis, record: IngestJobRecord) -> None:
    fake.set(f"ingest:job:{record.job_id}", json.dumps(record.to_dict()))


@pytest.fixture(autouse=True)
def _max_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INGEST_JOB_MAX_ATTEMPTS", "3")


def test_handle_failure_requeues_until_max_attempts() -> None:
    fake = _FakeRedis()
    record = IngestJobRecord(job_id="job-1", namespace="ns-1", attempts=0)
    _store_record(fake, record)

    with patch("api.jobs.ingest_queue._redis_client", return_value=fake):
        handle_ingest_job_failure(record, error="first failure")
        assert record.attempts == 1
        assert record.status == "queued"
        assert INGEST_QUEUE_KEY in fake.lists
        assert INGEST_DLQ_KEY not in fake.lists

        handle_ingest_job_failure(record, error="second failure")
        assert record.attempts == 2
        assert INGEST_DLQ_KEY not in fake.lists

        handle_ingest_job_failure(record, error="third failure")
        assert record.attempts == 3
        assert record.status == "error"
        assert INGEST_DLQ_KEY in fake.lists
        dlq = json.loads(fake.lists[INGEST_DLQ_KEY][0])
        assert dlq["job_id"] == "job-1"
        assert dlq["error"] == "third failure"


def test_list_dlq_entries_returns_parsed_items(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    fake = _FakeRedis()
    fake.lpush(INGEST_DLQ_KEY, json.dumps({"job_id": "a", "error": "boom"}))
    with patch("api.jobs.ingest_queue._redis_client", return_value=fake):
        items = list_dlq_entries(limit=10)
    assert items == [{"job_id": "a", "error": "boom"}]


def test_requeue_dlq_job_resets_attempts_and_enqueues(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    fake = _FakeRedis()
    entry = json.dumps({"job_id": "job-x", "namespace": "ns-x", "error": "fail"})
    fake.lpush(INGEST_DLQ_KEY, entry)
    record = IngestJobRecord(
        job_id="job-x",
        namespace="ns-x",
        status="error",
        attempts=3,
        last_error="fail",
        finished_at=1.0,
    )
    _store_record(fake, record)

    with patch("api.jobs.ingest_queue._redis_client", return_value=fake):
        assert requeue_dlq_job("job-x") is True
        assert fake.lists.get(INGEST_DLQ_KEY, []) == []
        assert INGEST_QUEUE_KEY in fake.lists
        updated = json.loads(fake.kv["ingest:job:job-x"])
        assert updated["attempts"] == 0
        assert updated["last_error"] is None
        assert updated["status"] == "queued"


def test_ingest_max_attempts_env_override() -> None:
    with patch.dict(os.environ, {"INGEST_JOB_MAX_ATTEMPTS": "5"}):
        assert ingest_max_attempts() == 5
