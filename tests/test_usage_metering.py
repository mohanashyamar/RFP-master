"""Usage metering emits events to Redis stream when configured."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from api.middleware.usage_metering import emit_usage_event


def test_emit_usage_event_writes_to_redis_stream(monkeypatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    mock_client = MagicMock()
    with patch("api.middleware.redis_client.get_redis_client", return_value=mock_client):
        emit_usage_event(org_id="org-a", event_type="search", metadata={"route": "test"})
    mock_client.xadd.assert_called_once()
    args, kwargs = mock_client.xadd.call_args
    assert args[0] == "usage:events"
    assert "data" in args[1]


def test_emit_usage_event_noop_without_redis(monkeypatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    with patch("api.middleware.redis_client.get_redis_client", return_value=None):
        emit_usage_event(org_id="org-a", event_type="search")
