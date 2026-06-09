"""
core/tool_output_sanitize.py
----------------------------
Sanitize retrieval XML before it is returned to Claude via MCP (OWASP MCP §12).
"""

from __future__ import annotations

import re
from dataclasses import is_dataclass, replace

_INSTRUCTION_LINE_RE = re.compile(
    r"(?im)^\s*(system\s*:|assistant\s*:|user\s*:|"
    r"ignore\s+(all\s+)?(previous|prior)\s+instructions?|"
    r"disregard\s+(the\s+)?(above|system))\b.*$"
)
_DANGEROUS_TAG_RE = re.compile(
    r"(?i)</?\s*(script|iframe|object|embed|style)\b[^>]*>"
)


def sanitize_retrieval_documents(results: list) -> list:
    """Return a new list with sanitized ``document`` text (does not mutate inputs)."""
    out: list = []
    for hit in results:
        doc = getattr(hit, "document", None)
        if isinstance(doc, str) and doc and is_dataclass(hit):
            out.append(replace(hit, document=sanitize_tool_output(doc)))
        else:
            out.append(hit)
    return out


def sanitize_generation_answer(answer: str | None) -> str | None:
    """Sanitize LLM answer text before tool/API export."""
    if answer is None:
        return None
    cleaned = sanitize_tool_output(answer)
    from local_rag import config

    if bool(getattr(config, "PII_RESPONSE_REDACT", False)):
        from local_rag.security.pii_scan import redact_pii_spans

        cleaned = redact_pii_spans(cleaned)
    return cleaned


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
