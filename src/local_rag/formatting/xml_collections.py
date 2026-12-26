"""Document-collection grouping for XML context formatting."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from local_rag.prompt.types import CollectionPromptConfig
from local_rag.tool_output_sanitize import escape_xml_delimiter_tags, sanitize_tool_output

_DEFAULT_COLLECTION = "_default"


def _corpus_type_for_result(res: Any) -> str:
    raw = getattr(res, "corpus_type", None) or ""
    text = str(raw).strip()
    return text or _DEFAULT_COLLECTION


def _preamble_for_type(
    corpus_type: str,
    collection_configs: dict[str, CollectionPromptConfig],
) -> str:
    cfg = collection_configs.get(corpus_type)
    if cfg is None or not cfg.preamble.strip():
        return ""
    return sanitize_tool_output(cfg.preamble.strip())


def _escape_xml_attr(value: Any) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _document_lines(res: Any, index: int) -> list[str]:
    source = _escape_xml_attr(getattr(res, "source", "Unknown"))
    page = _escape_xml_attr(getattr(res, "page", "?"))
    doc = escape_xml_delimiter_tags(str(getattr(res, "document", "") or "").strip())
    score = getattr(res, "rerank_score", None)
    score_attr = f' relevance="{score:.3f}"' if score is not None else ""
    return [
        f'    <document index="{index}" source="{source}" page="{page}"{score_attr}>',
        f"      {doc}",
        "    </document>",
    ]


def format_grouped_document_collections(
    results: list[Any],
    *,
    root_tag: str,
    preamble_lines: tuple[str, ...],
    collection_configs: dict[str, CollectionPromptConfig] | None,
    empty_message: str,
) -> str:
    if not results:
        return f"<{root_tag}>\n  {empty_message}\n</{root_tag}>"
    configs = collection_configs or {}
    grouped: dict[str, list[Any]] = defaultdict(list)
    for res in results:
        grouped[_corpus_type_for_result(res)].append(res)
    lines = [f"<{root_tag}>"]
    lines.extend(preamble_lines)
    ordered_types = sorted(grouped.keys(), key=lambda key: (key == _DEFAULT_COLLECTION, key))
    for corpus_type in ordered_types:
        items = grouped[corpus_type]
        lines.append(f'  <document_collection type="{corpus_type}">')
        preamble = _preamble_for_type(corpus_type, configs)
        if preamble:
            lines.append("    <reading_instructions>")
            lines.append(f"      {preamble}")
            lines.append("    </reading_instructions>")
        lines.append("    <documents>")
        for index, res in enumerate(items, 1):
            lines.extend(_document_lines(res, index))
        lines.append("    </documents>")
        lines.append("  </document_collection>")
    lines.append(f"</{root_tag}>")
    return sanitize_tool_output("\n".join(lines))
