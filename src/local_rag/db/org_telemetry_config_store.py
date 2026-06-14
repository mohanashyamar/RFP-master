"""CRUD for org_telemetry_config."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_config_patch import patch_field, patch_optional
from local_rag.db.org_telemetry_config_types import OrgTelemetryConfigRow
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text


def get_org_telemetry_config(org_id: str) -> OrgTelemetryConfigRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT enabled, otlp_endpoint, service_name, headers_enc, updated_at
            FROM org_telemetry_config
            WHERE org_id = %s
            """,
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return OrgTelemetryConfigRow(
        org_id=oid,
        enabled=bool(row[0]),
        otlp_endpoint=str(row[1]).strip() if row[1] else None,
        service_name=str(row[2]).strip() if row[2] else None,
        headers_enc=str(row[3]) if row[3] else None,
        updated_at=row[4],
    )


def decrypt_org_telemetry_headers(row: OrgTelemetryConfigRow) -> dict[str, str]:
    stored = (row.headers_enc or "").strip()
    if not stored:
        return {}
    plain = decrypt_text(stored).strip()
    if not plain:
        return {}
    parsed = json.loads(plain)
    if not isinstance(parsed, dict):
        return {}
    return {str(k): str(v) for k, v in parsed.items()}


def upsert_org_telemetry_config(
    org_id: str,
    *,
    enabled: bool | None = None,
    otlp_endpoint: str | None = None,
    service_name: str | None = None,
    headers_plain: dict[str, str] | None = None,
    clear_headers: bool = False,
) -> OrgTelemetryConfigRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org telemetry config.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    existing = get_org_telemetry_config(oid)
    now = datetime.now(UTC)
    enabled_value = patch_field(enabled, existing, "enabled", default=False)
    endpoint_value = patch_optional(otlp_endpoint, existing, "otlp_endpoint")
    service_value = patch_optional(service_name, existing, "service_name")
    if clear_headers:
        headers_enc = None
    elif headers_plain is not None:
        headers_enc = encrypt_text(json.dumps(headers_plain))
    elif existing is not None:
        headers_enc = existing.headers_enc
    else:
        headers_enc = None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_telemetry_config (
                org_id, enabled, otlp_endpoint, service_name, headers_enc, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                enabled = EXCLUDED.enabled,
                otlp_endpoint = EXCLUDED.otlp_endpoint,
                service_name = EXCLUDED.service_name,
                headers_enc = EXCLUDED.headers_enc,
                updated_at = EXCLUDED.updated_at
            """,
            (oid, enabled_value, endpoint_value, service_value, headers_enc, now),
        )
        conn.commit()
    saved = get_org_telemetry_config(oid)
    if saved is None:
        raise RuntimeError("Failed to load telemetry config after upsert.")
    return saved


def delete_org_telemetry_config(org_id: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip()
    if not oid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM org_telemetry_config WHERE org_id = %s", (oid,))
        conn.commit()
        return bool(cur.rowcount)


def effective_org_telemetry_payload(org_id: str) -> dict[str, object]:
    row = get_org_telemetry_config(org_id)
    return {
        "org_id": (org_id or "").strip(),
        "configured": row is not None,
        "enabled": row.enabled if row else False,
        "otlp_endpoint": row.otlp_endpoint if row else None,
        "service_name": row.service_name if row else None,
        "has_headers": bool(row and row.headers_enc),
    }
