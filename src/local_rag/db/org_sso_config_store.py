"""CRUD for org_sso_config including SAML metadata pinning, presets, test gate, and JIT."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

from local_rag.db.org_config_patch import patch_field, patch_optional
from local_rag.db.org_sso_config_types import (
    OrgSsoConfigRow,
    SSO_PROVIDER_OIDC,
    SSO_PROVIDER_PRESETS,
    SSO_PROVIDER_SAML,
    SUPPORTED_SSO_PROVIDERS,
)
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text

_SELECT_COLUMNS = """
    provider, discovery_url, client_id, client_secret_enc,
    saml_metadata_url, saml_entity_id, enabled, force_sso,
    created_at, updated_at,
    provider_preset, pinned_idp_entity_id, pinned_idp_sso_url,
    pinned_idp_certs_json, pinned_idp_prev_certs_json,
    metadata_pinned_at, metadata_refreshed_at, cert_change_alert,
    last_test_succeeded_at, last_test_user_id,
    jit_enabled, jit_allowed_domains_json, jit_default_role
"""


def parse_json_str_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
    except (ValueError, TypeError):
        pass
    return []


def normalize_jit_domains(domains: list[str] | None) -> list[str]:
    if not domains:
        return []
    cleaned: list[str] = []
    for d in domains:
        val = str(d or "").strip().lower().lstrip("@")
        if val and "." in val and val not in cleaned:
            cleaned.append(val)
    return cleaned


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
        provider_preset=str(row[10]).strip() if row[10] else None,
        pinned_idp_entity_id=str(row[11]).strip() if row[11] else None,
        pinned_idp_sso_url=str(row[12]).strip() if row[12] else None,
        pinned_idp_certs_json=str(row[13]) if row[13] else None,
        pinned_idp_prev_certs_json=str(row[14]) if row[14] else None,
        metadata_pinned_at=row[15],  # type: ignore[arg-type]
        metadata_refreshed_at=row[16],  # type: ignore[arg-type]
        cert_change_alert=str(row[17]) if row[17] else None,
        last_test_succeeded_at=row[18],  # type: ignore[arg-type]
        last_test_user_id=str(row[19]) if row[19] else None,
        jit_enabled=bool(row[20]) if row[20] is not None else False,
        jit_allowed_domains_json=str(row[21]) if row[21] else None,
        jit_default_role=str(row[22]).strip() if row[22] else "member",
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
            f"SELECT {_SELECT_COLUMNS} FROM org_sso_config WHERE org_id = %s",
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
    provider_preset: str | None = None,
    discovery_url: str | None = None,
    client_id: str | None = None,
    client_secret_plain: str | None = None,
    clear_client_secret: bool = False,
    saml_metadata_url: str | None = None,
    saml_entity_id: str | None = None,
    enabled: bool | None = None,
    force_sso: bool | None = None,
    jit_enabled: bool | None = None,
    jit_allowed_domains: list[str] | None = None,
    jit_default_role: str | None = None,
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
    preset_value = patch_optional(provider_preset, existing, "provider_preset")
    if preset_value and preset_value not in SSO_PROVIDER_PRESETS:
        raise ValueError(f"Unsupported SSO provider preset: {preset_value}")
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
    jit_enabled_value = patch_field(jit_enabled, existing, "jit_enabled", default=False)
    if jit_allowed_domains is not None:
        jit_domains_json = json.dumps(normalize_jit_domains(jit_allowed_domains))
    elif existing is not None:
        jit_domains_json = existing.jit_allowed_domains_json
    else:
        jit_domains_json = None
    jit_role_value = (
        (jit_default_role or "").strip()
        or (existing.jit_default_role if existing else "member")
    )
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_sso_config (
                org_id, provider, provider_preset, discovery_url, client_id, client_secret_enc,
                saml_metadata_url, saml_entity_id, enabled, force_sso,
                jit_enabled, jit_allowed_domains_json, jit_default_role,
                created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                provider = EXCLUDED.provider,
                provider_preset = EXCLUDED.provider_preset,
                discovery_url = EXCLUDED.discovery_url,
                client_id = EXCLUDED.client_id,
                client_secret_enc = EXCLUDED.client_secret_enc,
                saml_metadata_url = EXCLUDED.saml_metadata_url,
                saml_entity_id = EXCLUDED.saml_entity_id,
                enabled = EXCLUDED.enabled,
                force_sso = EXCLUDED.force_sso,
                jit_enabled = EXCLUDED.jit_enabled,
                jit_allowed_domains_json = EXCLUDED.jit_allowed_domains_json,
                jit_default_role = EXCLUDED.jit_default_role,
                updated_at = EXCLUDED.updated_at
            """,
            (
                oid,
                provider_value,
                preset_value,
                discovery_value,
                client_id_value,
                secret_enc,
                saml_meta_value,
                saml_entity_value,
                enabled_value,
                force_value,
                jit_enabled_value,
                jit_domains_json,
                jit_role_value,
                existing.created_at if existing else now,
                now,
            ),
        )
        conn.commit()
    saved = get_org_sso_config(oid)
    if saved is None:
        raise RuntimeError("Failed to load SSO config after upsert.")
    return saved


def record_sso_test_success(org_id: str, *, actor_user_id: str | None = None) -> None:
    if not is_postgres_store_enabled():
        return
    oid = (org_id or "").strip()
    if not oid:
        return
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE org_sso_config
            SET last_test_succeeded_at = now(),
                last_test_user_id = %s,
                updated_at = now()
            WHERE org_id = %s
            """,
            (actor_user_id, oid),
        )
        conn.commit()


def update_pinned_saml_metadata(
    org_id: str,
    *,
    entity_id: str,
    sso_url: str,
    certs: list[str],
    prev_certs: list[str] | None = None,
    cert_change_alert: str | None = None,
) -> None:
    if not is_postgres_store_enabled():
        return
    oid = (org_id or "").strip()
    if not oid:
        return
    now = datetime.now(UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE org_sso_config
            SET pinned_idp_entity_id = %s,
                pinned_idp_sso_url = %s,
                pinned_idp_certs_json = %s,
                pinned_idp_prev_certs_json = %s,
                metadata_pinned_at = COALESCE(metadata_pinned_at, %s),
                metadata_refreshed_at = %s,
                cert_change_alert = %s,
                updated_at = %s
            WHERE org_id = %s
            """,
            (
                entity_id,
                sso_url,
                json.dumps(certs),
                json.dumps(prev_certs or []),
                now,
                now,
                cert_change_alert,
                now,
                oid,
            ),
        )
        conn.commit()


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


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.isoformat()


def effective_org_sso_payload(org_id: str) -> dict[str, object]:
    row = get_org_sso_config(org_id)
    public_api = os.getenv("SMARTD_PUBLIC_API_URL", "").strip()
    provider = row.provider if row else SSO_PROVIDER_OIDC
    redirect_uri = _sso_redirect_uri(public_api, row)
    return {
        "org_id": (org_id or "").strip(),
        "configured": row is not None,
        "provider": provider,
        "provider_preset": row.provider_preset if row else None,
        "discovery_url": row.discovery_url if row else None,
        "client_id": row.client_id if row else None,
        "has_client_secret": bool(row and row.client_secret_enc),
        "saml_metadata_url": row.saml_metadata_url if row else None,
        "saml_entity_id": row.saml_entity_id if row else None,
        "enabled": row.enabled if row else False,
        "force_sso": row.force_sso if row else False,
        "authorize_path": f"/api/auth/sso/{org_id}/authorize" if row and row.enabled else None,
        "redirect_uri": redirect_uri,
        "metadata_pinned": bool(row and row.pinned_idp_entity_id and row.pinned_idp_sso_url),
        "pinned_idp_entity_id": row.pinned_idp_entity_id if row else None,
        "metadata_pinned_at": _iso(row.metadata_pinned_at) if row else None,
        "metadata_refreshed_at": _iso(row.metadata_refreshed_at) if row else None,
        "cert_change_alert": row.cert_change_alert if row else None,
        "last_test_succeeded_at": _iso(row.last_test_succeeded_at) if row else None,
        "jit_enabled": row.jit_enabled if row else False,
        "jit_allowed_domains": parse_json_str_list(row.jit_allowed_domains_json) if row else [],
        "jit_default_role": row.jit_default_role if row else "member",
        "presets": SSO_PROVIDER_PRESETS,
    }

def find_sso_org_by_email_domain(domain: str) -> dict[str, object] | None:
    """Find an enabled, configured SSO org whose allowed domains include `domain`."""
    if not is_postgres_store_enabled():
        return None
    cleaned = (domain or "").strip().lower().lstrip("@")
    if not cleaned or "." not in cleaned:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT org_id, provider, discovery_url, client_id, saml_metadata_url,
                   force_sso, jit_allowed_domains_json
            FROM org_sso_config
            WHERE enabled = true
            ORDER BY updated_at DESC
            """
        ).fetchall()
    for row in rows:
        org_id = str(row[0]).strip()
        provider = str(row[1]).strip()
        discovery_url = str(row[2] or "").strip()
        client_id = str(row[3] or "").strip()
        saml_meta = str(row[4] or "").strip()
        force_sso = bool(row[5])
        domains = normalize_jit_domains(parse_json_str_list(str(row[6]) if row[6] else None))
        if cleaned not in domains:
            continue
        ready = (
            (provider == SSO_PROVIDER_OIDC and bool(discovery_url and client_id))
            or (provider == SSO_PROVIDER_SAML and bool(saml_meta))
        )
        if not ready:
            continue
        return {
            "org_id": org_id,
            "provider": provider,
            "force_sso": force_sso,
        }
    return None
