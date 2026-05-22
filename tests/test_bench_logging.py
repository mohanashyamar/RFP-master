"""Bench log file handler and phase filter."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))


def test_bench_phase_filter_accepts_bench_phases() -> None:
    from local_rag.logging_config import BenchPhaseFilter
    from local_rag.logger import log_context

    filt = BenchPhaseFilter()
    record = logging.LogRecord("rfp_system", logging.INFO, "", 0, "msg", (), None)
    with log_context(phase="bench-upload"):
        assert filt.filter(record) is True
    with log_context(phase="ingest"):
        assert filt.filter(record) is False


def test_attach_bench_file_handler_is_idempotent() -> None:
    import local_rag.logging_config as lc
    from local_rag.logging_config import attach_bench_file_handler

    attach_bench_file_handler()
    first = lc._BENCH_HANDLER
    attach_bench_file_handler()
    assert lc._BENCH_HANDLER is first
    assert first is not None
