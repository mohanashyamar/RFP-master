"""XML-delimited context formatter (Anthropic hybrid delimiter pattern)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from local_rag.formatting.xml_collections import format_grouped_document_collections
from local_rag.prompt.types import CollectionPromptConfig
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
    collection_configs: tuple[CollectionPromptConfig, ...] = ()

    def format(self, results: list[Any]) -> str:
        configs = {row.corpus_type: row for row in self.collection_configs if row.corpus_type}
        return format_grouped_document_collections(
            results,
            root_tag=self.root_tag,
            preamble_lines=self.preamble_lines,
            collection_configs=configs,
            empty_message=DEFAULT_EMPTY_MESSAGE,
        )


def default_max_context_chars() -> int:
    from local_rag.formatting.token_budget import default_max_context_chars as _token_budget_chars

    return _token_budget_chars()


def _formatter_for_profile(
    profile_id: str | None,
    collection_configs: tuple[CollectionPromptConfig, ...] = (),
) -> XmlDelimitedFormatter:
    from local_rag.formatting.profiles import DEFAULT_CONTEXT_PROFILE, get_context_formatter

    key = (profile_id or DEFAULT_CONTEXT_PROFILE).strip() or DEFAULT_CONTEXT_PROFILE
    try:
        base = get_context_formatter(key)
    except ValueError:
        base = get_context_formatter(DEFAULT_CONTEXT_PROFILE)
    return XmlDelimitedFormatter(
        root_tag=base.root_tag,
        preamble_lines=base.preamble_lines,
        collection_configs=collection_configs,
    )


def compile_xml_context(
    results: list[Any],
    max_context_chars: int | None = None,
    *,
    profile_id: str | None = None,
    collection_configs: tuple[CollectionPromptConfig, ...] = (),
) -> str:
    """XML context with optional profile and character budget for LLM prompts."""
    formatter = _formatter_for_profile(profile_id, collection_configs)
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


def wrap_mcp_tool_output(*, directive: str, data: str) -> str:
    directive_text = sanitize_tool_output((directive or "").strip())
    body = sanitize_tool_output((data or "").strip())
    parts = ["<platform_directive>", directive_text, "</platform_directive>"]
    if body:
        parts.extend(["<tool_output_data>", body, "</tool_output_data>"])
    return "\n".join(parts)
