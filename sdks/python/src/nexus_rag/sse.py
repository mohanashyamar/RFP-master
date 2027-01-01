"""Parse Server-Sent Events from generate/stream endpoints."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from typing import Any

from nexus_rag.errors import NexusStreamError
from nexus_rag.models import StreamEvent


def iter_sse_events(lines: Iterator[str]) -> Iterator[StreamEvent]:
    data_lines: list[str] = []
    for raw in lines:
        line = raw.rstrip("\r")
        if line.startswith(":"):
            continue
        if line == "":
            event = _event_from_data(data_lines)
            data_lines = []
            if event is not None:
                yield event
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    event = _event_from_data(data_lines)
    if event is not None:
        yield event


async def aiter_sse_events(lines: AsyncIterator[str]) -> AsyncIterator[StreamEvent]:
    data_lines: list[str] = []
    async for raw in lines:
        line = raw.rstrip("\r")
        if line.startswith(":"):
            continue
        if line == "":
            event = _event_from_data(data_lines)
            data_lines = []
            if event is not None:
                yield event
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    event = _event_from_data(data_lines)
    if event is not None:
        yield event


def _event_from_data(data_lines: list[str]) -> StreamEvent | None:
    if not data_lines:
        return None
    payload_text = "\n".join(data_lines)
    try:
        payload: Any = json.loads(payload_text)
    except json.JSONDecodeError as exc:
        raise NexusStreamError(f"Invalid SSE JSON payload: {payload_text[:200]}") from exc
    if not isinstance(payload, dict):
        raise NexusStreamError("SSE payload must be a JSON object")
    event_type = str(payload.get("type") or "")
    if event_type == "error":
        raise NexusStreamError(str(payload.get("error") or payload.get("detail") or "Generation stream failed"))
    return StreamEvent.model_validate(payload)
