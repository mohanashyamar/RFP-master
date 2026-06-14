"""CRUD for org_webhook_config."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_config_patch import patch_field, patch_optional
from local_rag.db.org_webhook_config_types import (
    DEFAULT_WEBHOOK_BACKOFF_SECONDS,
    DEFAULT_WEBHOOK_MAX_ATTEMPTS,
    DEFAULT_WEBHOOK_TIMEOUT_SECONDS,
    OrgWebhookConfigRow,
)
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text


def _backoff_from_db(raw: Any) -> tuple[int, ...]:
    if raw is None:
        return DEFAULT_WEBHOOK_BACKOFF_SECONDS
    if isinstance(raw, str):
        parsed = json.loads(raw)
    else:
        parsed = raw
    if not isinstance(parsed, list) or not parsed:
        return DEFAULT_WEBHOOK_BACKOFF_SECONDS
    values = tuple(max(1, int(item)) for item in parsed)
    return values or DEFAULT_WEBHOOK_BACKOFF_SECONDS


def _row_from_db(org_id: str, row: tuple[Any, ...]) -> OrgWebhookConfigRow:
    return OrgWebhookConfigRow(
        org_id=org_id,
        webhook_url=str(row[0]).strip() if row[0] else None,
        webhook_secret_enc=str(row[1]) if row[1] else None,
        timeout_seconds=int(row[2]),
        max_attempts=int(row[3]),
        backoff_seconds=_backoff_from_db(row[4]),
        enabled=bool(row[5]),
        updated_at=row[6],
    )


def get_org_webhook_config(org_id: str) -> OrgWebhookConfigRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT webhook_url, webhook_secret_enc, timeout_seconds, max_attempts,
                   backoff_seconds, enabled, updated_at
            FROM org_webhook_config
            WHERE org_id = %s
            """,
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return _row_from_db(oid, row)


def decrypt_org_webhook_secret(row: OrgWebhookConfigRow) -> str:
    stored = (row.webhook_secret_enc or "").strip()
    if not stored:
        return ""
    return decrypt_text(stored).strip()


def _resolve_webhook_secret(
    *,
    existing: OrgWebhookConfigRow | None,
    webhook_secret_plain: str | None,
    clear_secret: bool,
) -> str | None:
    if clear_secret:
        return None
    if webhook_secret_plain is not None and webhook_secret_plain.strip():
        return encrypt_text(webhook_secret_plain.strip())
    if existing is not None:
        return existing.webhook_secret_enc
    return None


def _resolve_backoff_seconds(
    backoff_seconds: list[int] | None,
    existing: OrgWebhookConfigRow | None,
) -> tuple[int, ...]:
    if backoff_seconds is not None:
        return tuple(max(1, int(v)) for v in backoff_seconds)
    if existing is not None:
        return existing.backoff_seconds
    return DEFAULT_WEBHOOK_BACKOFF_SECONDS


def upsert_org_webhook_config(
    org_id: str,
    *,
    webhook_url: str | None = None,
    webhook_secret_plain: str | None = None,
    clear_secret: bool = False,
    timeout_seconds: int | None = None,
    max_attempts: int | None = None,
    backoff_seconds: list[int] | None = None,
    enabled: bool | None = None,
) -> OrgWebhookConfigRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org webhook config.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    existing = get_org_webhook_config(oid)
    now = datetime.now(UTC)
    secret_enc = _resolve_webhook_secret(
        existing=existing,
        webhook_secret_plain=webhook_secret_plain,
        clear_secret=clear_secret,
    )
    url_value = patch_optional(webhook_url, existing, "webhook_url")
    timeout_value = patch_field(
        timeout_seconds, existing, "timeout_seconds", default=DEFAULT_WEBHOOK_TIMEOUT_SECONDS,
    )
    attempts_value = patch_field(
        max_attempts, existing, "max_attempts", default=DEFAULT_WEBHOOK_MAX_ATTEMPTS,
    )
    backoff_value = _resolve_backoff_seconds(backoff_seconds, existing)
    enabled_value = patch_field(enabled, existing, "enabled", default=True)
    backoff_json = json.dumps(list(backoff_value))
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_webhook_config (
                org_id, webhook_url, webhook_secret_enc, timeout_seconds, max_attempts,
                backoff_seconds, enabled, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                webhook_url = EXCLUDED.webhook_url,
                webhook_secret_enc = EXCLUDED.webhook_secret_enc,
                timeout_seconds = EXCLUDED.timeout_seconds,
                max_attempts = EXCLUDED.max_attempts,
                backoff_seconds = EXCLUDED.backoff_seconds,
                enabled = EXCLUDED.enabled,
                updated_at = EXCLUDED.updated_at
            """,
            (
                oid,
                url_value,
                secret_enc,
                timeout_value,
                attempts_value,
                backoff_json,
                enabled_value,
                now,
            ),
        )
        conn.commit()
    return OrgWebhookConfigRow(
        org_id=oid,
        webhook_url=url_value,
        webhook_secret_enc=secret_enc,
        timeout_seconds=timeout_value,
        max_attempts=attempts_value,
        backoff_seconds=backoff_value,
        enabled=enabled_value,
        updated_at=now,
    )


def delete_org_webhook_config(org_id: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip()
    if not oid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM org_webhook_config WHERE org_id = %s", (oid,))
        conn.commit()
        return bool(cur.rowcount)


def effective_org_webhook_payload(org_id: str) -> dict[str, object]:
    row = get_org_webhook_config(org_id)
    has_secret = bool(row and row.webhook_secret_enc)
    global_secret = bool(os.getenv("INGEST_WEBHOOK_SECRET", "").strip())
    return {
        "org_id": (org_id or "").strip(),
        "configured": row is not None,
        "webhook_url": row.webhook_url if row else None,
        "has_secret": has_secret,
        "uses_global_secret_fallback": not has_secret and global_secret,
        "timeout_seconds": row.timeout_seconds if row else DEFAULT_WEBHOOK_TIMEOUT_SECONDS,
        "max_attempts": row.max_attempts if row else DEFAULT_WEBHOOK_MAX_ATTEMPTS,
        "backoff_seconds": list(row.backoff_seconds) if row else list(DEFAULT_WEBHOOK_BACKOFF_SECONDS),
        "enabled": row.enabled if row else False,
    }
