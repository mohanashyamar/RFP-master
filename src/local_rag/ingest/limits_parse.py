"""Parse-time memory guards (decompression / section expansion bombs)."""

from __future__ import annotations

from local_rag.ingest.limits_env import (
    max_parsed_file_bytes,
    max_parsed_section_bytes,
)


def utf8_byte_length(text: str) -> int:
    return len(text.encode("utf-8"))


def assert_parsed_section_within_limit(text: str, *, source_label: str) -> None:
    size = utf8_byte_length(text)
    limit = max_parsed_section_bytes()
    if size > limit:
        raise ValueError(
            f"{source_label}: parsed section exceeds {limit} bytes ({size} bytes) — "
            "possible decompression bomb; raise INGEST_PARSE_MAX_SECTION_BYTES or split the file."
        )


class ParsedFileByteBudget:
    """Tracks cumulative parsed UTF-8 bytes for one source file."""

    def __init__(self, *, source_label: str) -> None:
        self._source_label = source_label
        self._total = 0
        self._limit = max_parsed_file_bytes()

    def add_section(self, text: str) -> None:
        assert_parsed_section_within_limit(text, source_label=self._source_label)
        size = utf8_byte_length(text)
        self._total += size
        if self._total > self._limit:
            raise ValueError(
                f"{self._source_label}: cumulative parsed text exceeds "
                f"{self._limit} bytes ({self._total} bytes)."
            )
