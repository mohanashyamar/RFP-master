"""Shared validation guards for vectors, SQL identifiers, filter keys, and paths."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from typing import Any

_SQL_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MAX_FILTER_DEPTH = 16
MAX_FILTER_IN_VALUES = 500


def validate_in_values(values: Any, *, field: str, op: str = "$in") -> list[Any]:
    """Validate that an $in/$nin list is a list within MAX_FILTER_IN_VALUES."""
    if not isinstance(values, list):
        raise ValueError(f"Filter operator {op!r} for field {field!r} requires a list")
    if len(values) > MAX_FILTER_IN_VALUES:
        raise ValueError(
            f"Filter operator {op!r} for field {field!r} exceeds maximum list size "
            f"({len(values)} > {MAX_FILTER_IN_VALUES})"
        )
    return values


def validate_sql_identifier(name: str, *, label: str = "SQL identifier") -> str:
    """Reject identifiers that cannot safely be interpolated into SQL."""
    text = str(name or "").strip()
    if not _SQL_IDENTIFIER_RE.fullmatch(text):
        raise ValueError(f"Invalid {label}: {name!r}")
    return text


def validate_filter_key(key: Any) -> str:
    """Validate a metadata filter field name (non-empty string, no null bytes)."""
    if not isinstance(key, str):
        raise ValueError(f"Filter key must be a string, got {type(key).__name__}")
    text = key.strip()
    if not text or "\x00" in key:
        raise ValueError(f"Invalid filter key: {key!r}")
    return text


def validate_vector(
    vector: Sequence[float],
    *,
    expected_dim: int | None = None,
    label: str = "vector",
) -> list[float]:
    """Validate that a vector is non-empty, finite (no NaN/Inf), and matches expected_dim."""
    if vector is None or isinstance(vector, (str, bytes)):
        raise ValueError(f"{label} must be a sequence of finite floats")
    values: list[float] = []
    for item in vector:
        if isinstance(item, bool):
            raise ValueError(f"{label} contains non-numeric boolean value")
        try:
            val = float(item)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label} contains non-numeric value: {item!r}") from exc
        if not math.isfinite(val):
            raise ValueError(f"{label} contains non-finite value (NaN or Inf)")
        values.append(val)
    if not values:
        raise ValueError(f"{label} must not be empty")
    if expected_dim is not None and len(values) != expected_dim:
        raise ValueError(
            f"{label} dimension mismatch: expected {expected_dim}, got {len(values)}"
        )
    return values


def validate_vector_batch(
    vectors: Sequence[Sequence[float]],
    *,
    expected_dim: int | None = None,
) -> tuple[list[list[float]], int]:
    """Validate a batch of vectors for finiteness and consistent positive dimension."""
    if not vectors:
        return [], expected_dim or 0
    dim = expected_dim
    cleaned: list[list[float]] = []
    for idx, vec in enumerate(vectors):
        checked = validate_vector(vec, expected_dim=dim, label=f"vector at index {idx}")
        if dim is None:
            dim = len(checked)
        cleaned.append(checked)
    return cleaned, dim or 0


def validate_parallel_lengths(
    *,
    ids: Sequence[Any] | None = None,
    documents: Sequence[Any] | None = None,
    metadatas: Sequence[Any] | None = None,
    vectors: Sequence[Any] | None = None,
) -> int:
    """Ensure all supplied batch sequences have identical length."""
    named = [
        (name, seq)
        for name, seq in (
            ("ids", ids),
            ("documents", documents),
            ("metadatas", metadatas),
            ("vectors", vectors),
        )
        if seq is not None
    ]
    if not named:
        return 0
    expected = len(named[0][1])
    for name, seq in named[1:]:
        if len(seq) != expected:
            summary = ", ".join(f"{n}={len(s)}" for n, s in named)
            raise ValueError(f"Mismatched batch lengths ({summary})")
    return expected


def validate_path_segment(value: str, *, label: str = "path segment") -> str:
    """Reject path traversal or separator characters in a single path/key segment."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    text = value.strip()
    if (
        not text
        or text in {".", ".."}
        or "/" in text
        or "\\" in text
        or "\x00" in value
        or ".." in text
    ):
        raise ValueError(f"Invalid {label}: {value!r}")
    return text
