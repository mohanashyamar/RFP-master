"""Column name normalization for tabular sheets."""

from __future__ import annotations

import re

from local_rag.ingest.tabular.constants import _ANSWER_COL_HINTS, _QUESTION_COL_HINTS


def clean_headers(raw_columns) -> list[str]:
    """Sanitize pandas column names (unnamed / NaN → Column_N)."""
    cleaned: list[str] = []
    for i, col in enumerate(raw_columns):
        s = str(col).strip()
        if s.lower().startswith("unnamed:") or s in ("nan", "None", ""):
            cleaned.append(f"Column_{i + 1}")
        else:
            cleaned.append(s)
    return cleaned


def _header_has_hint(headers: list[str], hints: frozenset[str]) -> bool:
    for h in headers:
        lower = h.lower()
        if any(hint in lower for hint in hints):
            return True
    return False


def friendly_column_names(headers: list[str]) -> list[str]:
    """Map pandas .1 / .2 suffix columns to Question / Answer when semantically likely."""
    out = headers.copy()
    q_idxs = [i for i, h in enumerate(headers) if re.search(r"\.1$", h)]
    a_idxs = [i for i, h in enumerate(headers) if re.search(r"\.2$", h)]
    has_q_hint = _header_has_hint(headers, _QUESTION_COL_HINTS)
    has_a_hint = _header_has_hint(headers, _ANSWER_COL_HINTS)
    if len(q_idxs) == 1 and len(a_idxs) == 1:
        out[q_idxs[0]] = "Question"
        out[a_idxs[0]] = "Answer"
    elif len(q_idxs) == 1 and (has_q_hint or has_a_hint):
        out[q_idxs[0]] = "Question"
    elif len(a_idxs) == 1 and has_a_hint:
        out[a_idxs[0]] = "Answer"
    return out


def dedupe_column_names(headers: list[str]) -> list[str]:
    """Ensure unique labels so ``df[col]`` is always a Series."""
    seen: dict[str, int] = {}
    unique: list[str] = []
    for name in headers:
        if name not in seen:
            seen[name] = 1
            unique.append(name)
            continue
        seen[name] += 1
        unique.append(f"{name}__{seen[name]}")
    return unique


def collapse_duplicate_header_columns(headers: list[str]) -> list[int]:
    """Return column indices to keep, dropping phantom ``Base__2`` merge duplicates."""
    keep: list[int] = []
    for i, name in enumerate(headers):
        if "__" in name:
            base, suffix = name.rsplit("__", 1)
            if suffix.isdigit() and base in headers[:i]:
                continue
        keep.append(i)
    return keep if keep else list(range(len(headers)))
