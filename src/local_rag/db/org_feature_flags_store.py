"""CRUD for org_feature_flags."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_config_patch import patch_field
from local_rag.db.org_feature_flags_types import OrgFeatureFlagsRow, normalize_audit_mode
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled


def _row_from_db(org_id: str, row: tuple[Any, ...]) -> OrgFeatureFlagsRow:
    return OrgFeatureFlagsRow(
        org_id=org_id,
        retrieval_rescue_enabled=bool(row[0]),
        retrieval_audit_mode=normalize_audit_mode(str(row[1])),
        pii_redaction_enabled=bool(row[2]),
        metadata_enrichment_enabled=bool(row[3]),
        quarantine_suspicious=bool(row[4]),
        mcp_local_inference_required=bool(row[5]),
        updated_at=row[6],
    )


def get_org_feature_flags(org_id: str) -> OrgFeatureFlagsRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT retrieval_rescue_enabled, retrieval_audit_mode, pii_redaction_enabled,
                   metadata_enrichment_enabled, quarantine_suspicious,
                   mcp_local_inference_required, updated_at
            FROM org_feature_flags
            WHERE org_id = %s
            """,
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return _row_from_db(oid, row)


def upsert_org_feature_flags(
    org_id: str,
    *,
    retrieval_rescue_enabled: bool | None = None,
    retrieval_audit_mode: str | None = None,
    pii_redaction_enabled: bool | None = None,
    metadata_enrichment_enabled: bool | None = None,
    quarantine_suspicious: bool | None = None,
    mcp_local_inference_required: bool | None = None,
) -> OrgFeatureFlagsRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org feature flags.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    existing = get_org_feature_flags(oid)
    now = datetime.now(UTC)
    values = {
        "retrieval_rescue_enabled": patch_field(
            retrieval_rescue_enabled, existing, "retrieval_rescue_enabled", default=False,
        ),
        "retrieval_audit_mode": normalize_audit_mode(
            patch_field(retrieval_audit_mode, existing, "retrieval_audit_mode", default="auto"),
        ),
        "pii_redaction_enabled": patch_field(
            pii_redaction_enabled, existing, "pii_redaction_enabled", default=False,
        ),
        "metadata_enrichment_enabled": patch_field(
            metadata_enrichment_enabled, existing, "metadata_enrichment_enabled", default=False,
        ),
        "quarantine_suspicious": patch_field(
            quarantine_suspicious, existing, "quarantine_suspicious", default=False,
        ),
        "mcp_local_inference_required": patch_field(
            mcp_local_inference_required, existing, "mcp_local_inference_required", default=True,
        ),
    }
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_feature_flags (
                org_id, retrieval_rescue_enabled, retrieval_audit_mode, pii_redaction_enabled,
                metadata_enrichment_enabled, quarantine_suspicious, mcp_local_inference_required,
                updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                retrieval_rescue_enabled = EXCLUDED.retrieval_rescue_enabled,
                retrieval_audit_mode = EXCLUDED.retrieval_audit_mode,
                pii_redaction_enabled = EXCLUDED.pii_redaction_enabled,
                metadata_enrichment_enabled = EXCLUDED.metadata_enrichment_enabled,
                quarantine_suspicious = EXCLUDED.quarantine_suspicious,
                mcp_local_inference_required = EXCLUDED.mcp_local_inference_required,
                updated_at = EXCLUDED.updated_at
            """,
            (
                oid,
                values["retrieval_rescue_enabled"],
                values["retrieval_audit_mode"],
                values["pii_redaction_enabled"],
                values["metadata_enrichment_enabled"],
                values["quarantine_suspicious"],
                values["mcp_local_inference_required"],
                now,
            ),
        )
        conn.commit()
    return OrgFeatureFlagsRow(org_id=oid, updated_at=now, **values)


def delete_org_feature_flags(org_id: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip()
    if not oid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM org_feature_flags WHERE org_id = %s", (oid,))
        conn.commit()
        return bool(cur.rowcount)
