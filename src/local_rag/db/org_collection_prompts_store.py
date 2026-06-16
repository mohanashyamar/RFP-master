"""CRUD for org_collection_prompts."""

from __future__ import annotations

from datetime import UTC, datetime

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.prompt.types import CollectionPromptConfig


def list_org_collection_prompts(org_id: str) -> list[CollectionPromptConfig]:
    if not is_postgres_store_enabled():
        return []
    oid = (org_id or "").strip()
    if not oid:
        return []
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT corpus_type, label, preamble, rerank_instruction
            FROM org_collection_prompts
            WHERE org_id = %s
            ORDER BY label
            """,
            (oid,),
        ).fetchall()
    return [
        CollectionPromptConfig(
            corpus_type=str(row[0] or ""),
            label=str(row[1] or ""),
            preamble=str(row[2] or ""),
            rerank_instruction=str(row[3] or ""),
        )
        for row in rows
    ]


def get_org_collection_prompt(org_id: str, corpus_type: str) -> CollectionPromptConfig | None:
    oid = (org_id or "").strip()
    ctype = (corpus_type or "").strip()
    if not oid or not ctype:
        return None
    for row in list_org_collection_prompts(oid):
        if row.corpus_type == ctype:
            return row
    return None


def upsert_org_collection_prompt(
    org_id: str,
    *,
    corpus_type: str,
    label: str,
    preamble: str = "",
    rerank_instruction: str = "",
) -> CollectionPromptConfig:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org collection prompts.")
    oid = (org_id or "").strip()
    ctype = (corpus_type or "").strip()
    if not oid or not ctype:
        raise ValueError("org_id and corpus_type are required")
    now = datetime.now(UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_collection_prompts (
                org_id, corpus_type, label, preamble, rerank_instruction, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (org_id, corpus_type) DO UPDATE SET
                label = EXCLUDED.label,
                preamble = EXCLUDED.preamble,
                rerank_instruction = EXCLUDED.rerank_instruction,
                updated_at = EXCLUDED.updated_at
            """,
            (oid, ctype, label.strip(), preamble, rerank_instruction, now),
        )
        conn.commit()
    saved = get_org_collection_prompt(oid, ctype)
    if saved is None:
        raise RuntimeError("Failed to load collection prompt after upsert.")
    return saved


def delete_org_collection_prompt(org_id: str, corpus_type: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip()
    ctype = (corpus_type or "").strip()
    if not oid or not ctype:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            "DELETE FROM org_collection_prompts WHERE org_id = %s AND corpus_type = %s",
            (oid, ctype),
        )
        conn.commit()
        return bool(cur.rowcount)


def max_collection_prompts_updated_at(org_id: str):
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            "SELECT max(updated_at) FROM org_collection_prompts WHERE org_id = %s",
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return row[0]
