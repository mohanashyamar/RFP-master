"""CRUD for org_prompt_config."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_config_patch import patch_field
from local_rag.db.org_prompt_config_types import OrgPromptConfigRow
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled


def _row_from_db(org_id: str, row: tuple[Any, ...]) -> OrgPromptConfigRow:
    return OrgPromptConfigRow(
        org_id=org_id,
        answer_system=str(row[0] or ""),
        user_template=str(row[1] or ""),
        mcp_instructions=str(row[2] or ""),
        rerank_instruction=str(row[3] or ""),
        context_profile=str(row[4] or ""),
        updated_at=row[5],
    )


def get_org_prompt_config(org_id: str) -> OrgPromptConfigRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT answer_system, user_template, mcp_instructions,
                   rerank_instruction, context_profile, updated_at
            FROM org_prompt_config WHERE org_id = %s
            """,
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return _row_from_db(oid, row)


def _merged_prompt_field(
    new_value: str | None,
    existing: OrgPromptConfigRow | None,
    attr: str,
) -> str:
    if new_value is not None:
        return str(new_value or "")
    return patch_field(None, existing, attr, default="")


def upsert_org_prompt_config(
    org_id: str,
    *,
    answer_system: str | None = None,
    user_template: str | None = None,
    mcp_instructions: str | None = None,
    rerank_instruction: str | None = None,
    context_profile: str | None = None,
    merge: bool = True,
) -> OrgPromptConfigRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org prompt config.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    existing = get_org_prompt_config(oid) if merge else None
    stored = OrgPromptConfigRow(
        org_id=oid,
        answer_system=_merged_prompt_field(answer_system, existing, "answer_system"),
        user_template=_merged_prompt_field(user_template, existing, "user_template"),
        mcp_instructions=_merged_prompt_field(mcp_instructions, existing, "mcp_instructions"),
        rerank_instruction=_merged_prompt_field(rerank_instruction, existing, "rerank_instruction"),
        context_profile=_merged_prompt_field(context_profile, existing, "context_profile"),
        updated_at=None,
    )
    now = datetime.now(UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_prompt_config (
                org_id, answer_system, user_template, mcp_instructions,
                rerank_instruction, context_profile, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                answer_system = EXCLUDED.answer_system,
                user_template = EXCLUDED.user_template,
                mcp_instructions = EXCLUDED.mcp_instructions,
                rerank_instruction = EXCLUDED.rerank_instruction,
                context_profile = EXCLUDED.context_profile,
                updated_at = EXCLUDED.updated_at
            """,
            (
                oid,
                stored.answer_system,
                stored.user_template,
                stored.mcp_instructions,
                stored.rerank_instruction,
                stored.context_profile,
                now,
            ),
        )
        conn.commit()
    saved = get_org_prompt_config(oid)
    if saved is None:
        raise RuntimeError("Failed to load org prompt config after upsert.")
    return saved


def delete_org_prompt_config(org_id: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip()
    if not oid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM org_prompt_config WHERE org_id = %s", (oid,))
        conn.commit()
        return bool(cur.rowcount)
