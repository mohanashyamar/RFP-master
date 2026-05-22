"""Lightweight trace spans for retrieval and generation outcomes."""

from __future__ import annotations

from dataclasses import dataclass, field
from time import perf_counter
from typing import Any


@dataclass
class TraceSpan:
    name: str
    duration_ms: float
    attributes: dict[str, Any] = field(default_factory=dict)


class TraceCollector:
    """Collect named spans for a single request."""

    def __init__(self) -> None:
        self._spans: list[TraceSpan] = []
        self._starts: dict[str, float] = {}

    def start(self, name: str) -> None:
        self._starts[name] = perf_counter()

    def end(self, name: str, **attributes: Any) -> None:
        started = self._starts.pop(name, None)
        if started is None:
            return
        duration_ms = (perf_counter() - started) * 1000.0
        self._spans.append(TraceSpan(name=name, duration_ms=round(duration_ms, 2), attributes=attributes))

    def spans(self) -> list[TraceSpan]:
        return list(self._spans)
