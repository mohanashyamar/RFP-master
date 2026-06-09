"""Preamble summary and parent-child rollup for TWO_ZONE sheets."""

from __future__ import annotations

from typing import Generator

from local_rag.index.parent_child import cap_parent_text, make_section_id
from local_rag.ingest.tabular.constants import _RERANK_TEXT_MAX_CHARS, _ROW_MIN_EMBED_CHARS
from local_rag.runtime_config.access import active_rag_config


def make_preamble_summary(
    name: str,
    sheet_name: str,
    preamble_lines: list[str],
) -> tuple[str, str]:
    """Build embed and rerank text for a preamble summary chunk."""
    body_lines = [f"[Source: {name} | Sheet: {sheet_name} | Zone: preamble]"]
    body_lines.append("Summary of sheet preamble:")
    body_lines.extend(f"- {line}" for line in preamble_lines[:30])
    if len(preamble_lines) > 30:
        body_lines.append(f"... ({len(preamble_lines) - 30} more line(s) omitted)")
    body = "\n".join(body_lines)
    rerank = body if len(body) <= _RERANK_TEXT_MAX_CHARS else body[:_RERANK_TEXT_MAX_CHARS] + "..."
    return body, rerank


def yield_preamble_chunks(
    *,
    name: str,
    ext: str,
    sheet_name: str,
    sheet_idx: int,
    total: int,
    preamble_lines: list[str],
    inline_ctx: str,
    meta_base: dict,
) -> Generator[tuple[str, dict], None, None]:
    """Emit preamble summary and line chunks, optionally with parent-child rollup."""
    if not preamble_lines:
        return
    summary_body, summary_rerank = make_preamble_summary(name, sheet_name, preamble_lines)
    yield f"{inline_ctx}\n{summary_body}", {
        **meta_base,
        "chunk_kind": "summary",
        "zone": "preamble",
        "rerank_text": summary_rerank,
    }
    use_parent_child = bool(active_rag_config().ingest.parent_child_rollup)
    if use_parent_child:
        parent_text = "\n".join(preamble_lines)
        section_id = make_section_id(f"{name}:{sheet_name}:preamble", parent_text)
        safe_parent = cap_parent_text(parent_text)
        for line_idx, line in enumerate(preamble_lines, start=1):
            if len(line.strip()) < _ROW_MIN_EMBED_CHARS:
                continue
            body = f"[Source: {name} | Sheet: {sheet_name}]\n{line}"
            chunk_text = f"{inline_ctx}\n{body}"
            yield chunk_text, {
                **meta_base,
                "chunk_kind": "zone_prose",
                "row_index": line_idx,
                "source_row": line_idx,
                "section_id": section_id,
                "parent_text": safe_parent,
                "rerank_text": line[:_RERANK_TEXT_MAX_CHARS],
            }
        return
    for line_idx, line in enumerate(preamble_lines, start=1):
        if len(line.strip()) < _ROW_MIN_EMBED_CHARS:
            continue
        body = f"[Source: {name} | Sheet: {sheet_name}]\n{line}"
        chunk_text = f"{inline_ctx}\n{body}"
        yield chunk_text, {
            **meta_base,
            "chunk_kind": "zone_prose",
            "row_index": line_idx,
            "source_row": line_idx,
            "rerank_text": line[:_RERANK_TEXT_MAX_CHARS],
        }
