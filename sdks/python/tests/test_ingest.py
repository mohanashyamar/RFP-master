from __future__ import annotations

import httpx

from tests.conftest import json_response, request_json


def test_start_ingest_sends_idempotency_key(mock_client):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/projects/handbook/ingest/start"
        assert request.headers.get("Idempotency-Key") == "abc"
        body = request_json(request)
        assert body["clean_first"] is False
        return json_response(
            200,
            {"status": "started", "project_id": "handbook", "file_count": 1, "inprocess": True, "job_id": "j1"},
        )

    result = mock_client(handler).start_ingest("handbook", idempotency_key="abc")
    assert result.job_id == "j1"


def test_wait_for_ingest_polls_until_terminal(mock_client):
    states = iter(
        [
            {"running": True, "status": "running"},
            {"running": False, "status": "done", "job_id": "j1"},
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(200, next(states))

    job = mock_client(handler).wait_for_ingest("handbook", timeout=2, poll_interval=0)
    assert job.status == "done"
    assert job.is_terminal
