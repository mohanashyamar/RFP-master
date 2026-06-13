"""Ensure enqueue and worker agree on the Redis ingest queue key."""

from __future__ import annotations

import json
from unittest.mock import patch

from api.jobs.ingest_queue import (
    INGEST_QUEUE_KEY,
    INGEST_QUEUES_SET_KEY,
    enqueue_ingest_job,
    resolve_ingest_queue_keys,
)


class _FakeRedis:
    def __init__(self) -> None:
        self.lists: dict[str, list[str]] = {}
        self.sets: dict[str, set[str]] = {}
        self.kv: dict[str, str] = {}

    def lpush(self, key: str, value: str) -> None:
        self.lists.setdefault(key, []).insert(0, value)

    def sadd(self, key: str, member: str) -> None:
        self.sets.setdefault(key, set()).add(member)

    def smembers(self, key: str) -> set[str]:
        return set(self.sets.get(key, set()))

    def set(self, key: str, value: str) -> None:
        self.kv[key] = value

    def get(self, key: str) -> str | None:
        return self.kv.get(key)


def test_enqueue_registers_queue_key_for_worker() -> None:
    fake = _FakeRedis()
    with patch("api.jobs.ingest_queue._redis_client", return_value=fake):
        record = enqueue_ingest_job("ns-test", {"project_id": "demo", "org_id": "default"})

    assert "ingest:queue:default" in fake.sets.get(INGEST_QUEUES_SET_KEY, set())
    assert "ingest:queue:default" in fake.lists
    payload = json.loads(fake.lists["ingest:queue:default"][0])
    assert payload["job_id"] == record.job_id
    assert payload["namespace"] == "ns-test"


def test_resolve_ingest_queue_keys_scoped_to_tenant(monkeypatch) -> None:
    fake = _FakeRedis()
    monkeypatch.setenv("TENANT_NAMESPACE", "acme")
    keys = resolve_ingest_queue_keys(fake)
    assert keys == ["ingest:queue:acme:high", "ingest:queue:acme"]
    assert "ingest:queue:acme:high" in fake.sets.get(INGEST_QUEUES_SET_KEY, set())
    assert "ingest:queue:acme" in fake.sets.get(INGEST_QUEUES_SET_KEY, set())


def test_resolve_ingest_queue_keys_uses_registered_set() -> None:
    fake = _FakeRedis()
    fake.sadd(INGEST_QUEUES_SET_KEY, INGEST_QUEUE_KEY)
    keys = resolve_ingest_queue_keys(fake)
    assert INGEST_QUEUE_KEY in keys


def test_resolve_ingest_queue_keys_falls_back_to_default() -> None:
    fake = _FakeRedis()
    keys = resolve_ingest_queue_keys(fake)
    assert INGEST_QUEUE_KEY in keys
