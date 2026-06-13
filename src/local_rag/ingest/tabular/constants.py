"""Shared constants for tabular ingest."""

from __future__ import annotations

import re

_ROW_CELL_MAX_CHARS = 1000
_ROW_TEXT_MAX_CHARS = 2000
_RERANK_TEXT_MAX_CHARS = 1800
_RERANK_QUESTION_MAX_CHARS = 600
_RERANK_ANSWER_MAX_CHARS = 1000
_RERANK_FALLBACK_CELL_MAX_CHARS = 400
_ROW_MIN_EMBED_CHARS = 20
_EMPTY_CELL_VALUES = frozenset({"", "nan", "None", "NaN"})

_ANSWER_COL_PATTERNS = frozenset({
    "response", "answer", "reply", "vendor", "comment",
    "proposed", "solution", "position", "remarks", "notes",
    "outcome", "status", "evidence", "compliance",
})

_QUESTION_COL_HINTS = frozenset({"question", "requirement", "req", "item", "description"})
_ANSWER_COL_HINTS = frozenset({"answer", "response", "reply", "vendor", "comment", "solution"})

_MATRIX_VOCAB = frozenset({
    "y", "n", "yes", "no", "true", "false", "✓", "✗", "x", "-", "na", "n/a",
})

_SEPARATOR_ROW_MARKERS = frozenset({"---", "…", "..."})

_UNIFORM_ROW_VALUE_ALLOWLIST = frozenset({
    "compliant", "yes", "no", "n/a", "na", "none", "all", "pass", "fail",
    "approved", "pending", "complete", "incomplete",
})

_SECTION_LABEL_MAX_CHARS = 80

_VALUE_HEADER_HINTS = frozenset({
    "baseline", "target", "actual", "score", "value", "result", "forecast",
    "plan", "budget", "variance", "weight", "rating", "total",
})

_ABSENT_IN_MAX_COLUMNS = 20
_GROUP_SUMMARY_DEFAULT_MAX_ROWS = 20
_FLAT_FALLBACK_CONFIDENCE = 0.4

_MONTH_ABBREVS = (
    "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
)
_PERIOD_HEADER_RE = re.compile(
    rf"^(?:{_MONTH_ABBREVS}|q[1-4]|fy\d{{2,4}}|\d{{4}}[-/]\d{{2}})",
    re.IGNORECASE,
)

CSV_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
