"""XML-delimited context formatter (Anthropic hybrid delimiter pattern)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from local_rag.tool_output_sanitize import sanitize_tool_output

DEFAULT_ROOT_TAG = "reference_materials"
DEFAULT_EMPTY_MESSAGE = "No relevant information found in knowledge base."


class ContextFormatter(Protocol):
    def format(self, results: list[Any]) -> str: ...


@dataclass(frozen=True)
class XmlDelimitedFormatter:
    """Wrap retrieved chunks in XML document boundaries for LLM context."""

    root_tag: str = DEFAULT_ROOT_TAG
    preamble_lines: tuple[str, ...] = ()

    def format(self, results: list[Any]) -> str:
        if not results:
            return (
                f"<{self.root_tag}>\n"
                f"  {DEFAULT_EMPTY_MESSAGE}\n"
                f"</{self.root_tag}>"
            )
        lines = [f"<{self.root_tag}>"]
        lines.extend(self.preamble_lines)
        for i, res in enumerate(results, 1):
            source = getattr(res, "source", "Unknown")
            page = getattr(res, "page", "?")
            doc = getattr(res, "document", "").strip()
            score = getattr(res, "rerank_score", None)
            score_attr = f' relevance="{score:.3f}"' if score is not None else ""
            lines.append(f'  <document index="{i}" source="{source}" page="{page}"{score_attr}>')
            lines.append(f"    {doc}")
            lines.append("  </document>")
        lines.append(f"</{self.root_tag}>")
        return sanitize_tool_output("\n".join(lines))


_RFP_FORMATTER = XmlDelimitedFormatter(
    root_tag="rfp_reference_materials",
    preamble_lines=(
        "  When drafting answers, mirror the tone, formality, and level of detail of these passages; avoid generic AI or marketing filler unless it appears here.",
        "  Answer as the company (we/our) in paragraphs, not as a summary of 'the documents' or 'the RFP response'.",
    ),
)


def default_max_context_chars() -> int:
    from local_rag import config
    max_tokens = int(getattr(config, "LLM_MAX_OUTPUT_TOKENS", 8192))
    return min(24_000, max(4_000, max_tokens * 3))


def _formatter_for_profile(profile_id: str | None) -> XmlDelimitedFormatter:
    if profile_id is None or profile_id.strip().lower() in ("", "rfp"):
        return _RFP_FORMATTER
    from local_rag.formatting.profiles import get_context_formatter

    try:
        return get_context_formatter(profile_id)
    except ValueError:
        return _RFP_FORMATTER


def compile_xml_context(
    results: list[Any],
    max_context_chars: int | None = None,
    *,
    profile_id: str | None = None,
) -> str:
    """XML context with optional profile and character budget for LLM prompts."""
    formatter = _formatter_for_profile(profile_id)
    budget = max_context_chars if max_context_chars is not None else default_max_context_chars()
    if not results or budget <= 0:
        return formatter.format(results)
    ordered = sorted(
        results,
        key=lambda r: getattr(r, "rerank_score", 0) or 0,
        reverse=True,
    )
    trimmed: list[Any] = []
    for res in ordered:
        trial = trimmed + [res]
        if len(formatter.format(trial)) > budget and trimmed:
            break
        trimmed = trial
    if not trimmed and ordered:
        trimmed = [ordered[0]]
    return formatter.format(trimmed)
