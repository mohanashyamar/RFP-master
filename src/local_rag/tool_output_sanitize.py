"""
core/tool_output_sanitize.py
----------------------------
Sanitize retrieval XML before it is returned to Claude via MCP (OWASP MCP §12).
"""

from __future__ import annotations

import re

_INSTRUCTION_LINE_RE = re.compile(
    r"(?im)^\s*(system\s*:|assistant\s*:|user\s*:|"
    r"ignore\s+(all\s+)?(previous|prior)\s+instructions?|"
    r"disregard\s+(the\s+)?(above|system))\b.*$"
)
_DANGEROUS_TAG_RE = re.compile(
    r"(?i)</?\s*(script|iframe|object|embed|style)\b[^>]*>"
)


def sanitize_tool_output(text: str) -> str:
    if not text:
        return text
    cleaned = _DANGEROUS_TAG_RE.sub("", text)
    lines: list[str] = []
    for line in cleaned.splitlines():
        if _INSTRUCTION_LINE_RE.match(line):
            lines.append("  [sanitized: removed instruction-like line]")
            continue
        lines.append(line)
    return "\n".join(lines)
