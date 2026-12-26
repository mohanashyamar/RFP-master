"""Per-file parse timeout and cooperative cancellation wrappers."""

from __future__ import annotations

import os
import queue
import threading
import time
from collections.abc import Iterator

from local_rag.ingest.cancel import CANCELLED_ERROR, IngestCancelToken
from local_rag.ingest.errors import IngestCancelled

_DEFAULT_PARSE_TIMEOUT_SECONDS = 300.0
_STREAM_END = object()


def _parse_timeout_seconds() -> float:
    raw = os.getenv("INGEST_PARSE_TIMEOUT_SECONDS", str(int(_DEFAULT_PARSE_TIMEOUT_SECONDS))).strip()
    if not raw:
        return _DEFAULT_PARSE_TIMEOUT_SECONDS
    try:
        return max(0.0, float(raw))
    except ValueError:
        return _DEFAULT_PARSE_TIMEOUT_SECONDS


def _parse_cancellable(
    filepath_str: str,
    ingest_source: str,
    cancel_token: IngestCancelToken | None,
) -> tuple[list[dict], int, int]:
    """Parse a file while respecting the cancel token and per-file parse timeout."""
    from local_rag.ingest.chunking import parse_file_chunks_with_quarantine

    parse_timeout = _parse_timeout_seconds()
    if cancel_token is None and parse_timeout <= 0:
        return parse_file_chunks_with_quarantine(filepath_str, ingest_source=ingest_source)

    result: list = []
    error: list = []

    def _worker() -> None:
        try:
            result.append(
                parse_file_chunks_with_quarantine(filepath_str, ingest_source=ingest_source)
            )
        except Exception as exc:  # noqa: BLE001
            error.append(exc)

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    started = time.monotonic()
    while thread.is_alive():
        thread.join(timeout=0.25)
        if parse_timeout > 0 and (time.monotonic() - started) > parse_timeout:
            raise TimeoutError(
                f"Parse timeout exceeded ({parse_timeout:.0f}s): {filepath_str}",
            )
        if cancel_token is not None and cancel_token.is_cancelled():
            raise IngestCancelled(CANCELLED_ERROR)
    if error:
        raise error[0]
    return result[0]


def iter_chunks_with_timeout(
    chunk_iter: Iterator[dict],
    *,
    filepath_str: str,
    cancel_token: IngestCancelToken | None,
) -> Iterator[dict]:
    """Wrap a streaming chunk iterator with the per-file parse timeout and cancel guard."""
    parse_timeout = _parse_timeout_seconds()
    if parse_timeout <= 0 and cancel_token is None:
        yield from chunk_iter
        return

    q: queue.Queue = queue.Queue(maxsize=256)
    error: list[BaseException] = []
    stop_flag = threading.Event()

    def _producer() -> None:
        try:
            for item in chunk_iter:
                if stop_flag.is_set():
                    return
                while not stop_flag.is_set():
                    try:
                        q.put(item, timeout=0.25)
                        break
                    except queue.Full:
                        continue
        except BaseException as exc:
            error.append(exc)
        finally:
            while not stop_flag.is_set():
                try:
                    q.put(_STREAM_END, timeout=0.25)
                    break
                except queue.Full:
                    continue

    thread = threading.Thread(target=_producer, daemon=True)
    thread.start()
    started = time.monotonic()
    try:
        while True:
            if cancel_token is not None and cancel_token.is_cancelled():
                raise IngestCancelled(CANCELLED_ERROR)
            if parse_timeout > 0 and (time.monotonic() - started) > parse_timeout:
                raise TimeoutError(
                    f"Parse timeout exceeded ({parse_timeout:.0f}s): {filepath_str}",
                )
            try:
                item = q.get(timeout=0.25)
            except queue.Empty:
                if not thread.is_alive():
                    break
                continue
            if item is _STREAM_END:
                break
            yield item
        if error:
            raise error[0]
    finally:
        stop_flag.set()
