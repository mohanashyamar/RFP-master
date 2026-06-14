"""CRUD for org_sso_config."""

from __future__ import annotations

import os
from datetime import UTC, datetime

from local_rag.db.org_config_patch import patch_field, patch_optional
from local_rag.db.org_sso_config_types import (
    OrgSsoConfigRow,
    SSO_PROVIDER_OIDC,
    SSO_PROVIDER_SAML,
    SUPPORTED_SSO_PROVIDERS,
)
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text


def _row_from_db(org_id: str, row: tuple[object, ...]) -> OrgSsoConfigRow:
    return OrgSsoConfigRow(
        org_id=org_id,
        provider=str(row[0]),
        discovery_url=str(row[1]).strip() if row[1] else None,
        client_id=str(row[2]).strip() if row[2] else None,
        client_secret_enc=str(row[3]) if row[3] else None,
        saml_metadata_url=str(row[4]).strip() if row[4] else None,
        saml_entity_id=str(row[5]).strip() if row[5] else None,
        enabled=bool(row[6]),
        force_sso=bool(row[7]),
        created_at=row[8],  # type: ignore[arg-type]
        updated_at=row[9],  # type: ignore[arg-type]
    )


def get_org_sso_config(org_id: str) -> OrgSsoConfigRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT provider, discovery_url, client_id, client_secret_enc,
                   saml_metadata_url, saml_entity_id, enabled, force_sso,
                   created_at, updated_at
            FROM org_sso_config
            WHERE org_id = %s
            """,
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return _row_from_db(oid, row)


def decrypt_org_sso_client_secret(row: OrgSsoConfigRow) -> str:
    stored = (row.client_secret_enc or "").strip()
    if not stored:
        return ""
    return decrypt_text(stored).strip()


def upsert_org_sso_config(
    org_id: str,
    *,
    provider: str | None = None,
    discovery_url: str | None = None,
    client_id: str | None = None,
    client_secret_plain: str | None = None,
    clear_client_secret: bool = False,
    saml_metadata_url: str | None = None,
    saml_entity_id: str | None = None,
    enabled: bool | None = None,
    force_sso: bool | None = None,
) -> OrgSsoConfigRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org SSO config.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    existing = get_org_sso_config(oid)
    now = datetime.now(UTC)
    provider_value = (provider or (existing.provider if existing else SSO_PROVIDER_OIDC)).strip().lower()
    if provider_value not in SUPPORTED_SSO_PROVIDERS:
        raise ValueError(f"Unsupported SSO provider: {provider}")
    if clear_client_secret:
        secret_enc = None
    elif client_secret_plain is not None and client_secret_plain.strip():
        secret_enc = encrypt_text(client_secret_plain.strip())
    elif existing is not None:
        secret_enc = existing.client_secret_enc
    else:
        secret_enc = None
    discovery_value = patch_optional(discovery_url, existing, "discovery_url")
    client_id_value = patch_optional(client_id, existing, "client_id")
    saml_meta_value = patch_optional(saml_metadata_url, existing, "saml_metadata_url")
    saml_entity_value = patch_optional(saml_entity_id, existing, "saml_entity_id")
    enabled_value = patch_field(enabled, existing, "enabled", default=False)
    force_value = patch_field(force_sso, existing, "force_sso", default=False)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_sso_config (
                org_id, provider, discovery_url, client_id, client_secret_enc,
                saml_metadata_url, saml_entity_id, enabled, force_sso,
                created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                provider = EXCLUDED.provider,
                discovery_url = EXCLUDED.discovery_url,
                client_id = EXCLUDED.client_id,
                client_secret_enc = EXCLUDED.client_secret_enc,
                saml_metadata_url = EXCLUDED.saml_metadata_url,
                saml_entity_id = EXCLUDED.saml_entity_id,
                enabled = EXCLUDED.enabled,
                force_sso = EXCLUDED.force_sso,
                updated_at = EXCLUDED.updated_at
            """,
            (
                oid,
                provider_value,
                discovery_value,
                client_id_value,
                secret_enc,
                saml_meta_value,
                saml_entity_value,
                enabled_value,
                force_value,
                existing.created_at if existing else now,
                now,
            ),
        )
        conn.commit()
    saved = get_org_sso_config(oid)
    if saved is None:
        raise RuntimeError("Failed to load SSO config after upsert.")
    return saved


def delete_org_sso_config(org_id: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip()
    if not oid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM org_sso_config WHERE org_id = %s", (oid,))
        conn.commit()
        return bool(cur.rowcount)


def _sso_redirect_uri(public_api: str, row: OrgSsoConfigRow | None) -> str | None:
    if not public_api or row is None or not row.enabled:
        return None
    base = public_api.rstrip("/")
    if row.provider == SSO_PROVIDER_OIDC:
        return f"{base}/api/auth/sso/callback"
    if row.provider == SSO_PROVIDER_SAML:
        return f"{base}/api/auth/sso/saml/acs"
    return None


def effective_org_sso_payload(org_id: str) -> dict[str, object]:
    row = get_org_sso_config(org_id)
    public_api = os.getenv("SMARTD_PUBLIC_API_URL", "").strip()
    provider = row.provider if row else SSO_PROVIDER_OIDC
    redirect_uri = _sso_redirect_uri(public_api, row)
    return {
        "org_id": (org_id or "").strip(),
        "configured": row is not None,
        "provider": provider,
        "discovery_url": row.discovery_url if row else None,
        "client_id": row.client_id if row else None,
        "has_client_secret": bool(row and row.client_secret_enc),
        "saml_metadata_url": row.saml_metadata_url if row else None,
        "saml_entity_id": row.saml_entity_id if row else None,
        "enabled": row.enabled if row else False,
        "force_sso": row.force_sso if row else False,
        "authorize_path": f"/api/auth/sso/{org_id}/authorize" if row and row.enabled else None,
        "redirect_uri": redirect_uri,
    }
