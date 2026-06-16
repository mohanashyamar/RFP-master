"""Resolve rerank instructions with org collection overrides."""

from __future__ import annotations

from local_rag.prompt.types import first_nonempty


def resolve_rerank_instruction(
    *,
    org_id: str | None,
    corpus_type: str | None,
    project_instruction: str,
) -> str:
    ctype = (corpus_type or "").strip()
    oid = (org_id or "").strip()
    if oid:
        from local_rag.db.org_prompt_config_store import get_org_prompt_config
        from local_rag.db.org_collection_prompts_store import get_org_collection_prompt

        org_row = get_org_prompt_config(oid)
        org_default = org_row.rerank_instruction if org_row else ""
        if ctype:
            collection = get_org_collection_prompt(oid, ctype)
            if collection is not None and collection.rerank_instruction.strip():
                return collection.rerank_instruction.strip()
        if org_default.strip():
            return org_default.strip()
    return first_nonempty(project_instruction)
