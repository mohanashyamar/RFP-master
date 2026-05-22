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


def sanitize_retrieval_documents(results: list) -> list:
    """Sanitize ``document`` text on search hits before MCP/API export."""
    for hit in results:
        doc = getattr(hit, "document", None)
        if isinstance(doc, str) and doc:
            hit.document = sanitize_tool_output(doc)
    return results


def sanitize_generation_answer(answer: str | None) -> str | None:
    """Sanitize LLM answer text before tool/API export."""
    if answer is None:
        return None
    return sanitize_tool_output(answer)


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
