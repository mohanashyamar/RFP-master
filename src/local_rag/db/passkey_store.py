"""Postgres-backed WebAuthn / FIDO2 passkey and single-use challenge store."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled

WEBAUTHN_CHALLENGE_TTL_MINUTES = 5
CHALLENGE_KIND_REGISTER = "register"
CHALLENGE_KIND_LOGIN = "login"


@dataclass(frozen=True)
class PasskeyRecord:
    id: str
    user_id: str
    credential_id: str
    public_key: str
    sign_count: int
    transports: list[str]
    name: str
    aaguid: str | None
    created_at: datetime | None
    last_used_at: datetime | None


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres and DATABASE_URL are required for passkeys.")


def _hash_challenge(challenge_b64: str) -> str:
    return hashlib.sha256((challenge_b64 or "").encode("utf-8")).hexdigest()


def _row_to_passkey(row: tuple[Any, ...]) -> PasskeyRecord:
    raw_transports = row[5] or "[]"
    try:
        parsed = json.loads(raw_transports)
        transports = [str(item) for item in parsed] if isinstance(parsed, list) else []
    except Exception:
        transports = []
    return PasskeyRecord(
        id=str(row[0]),
        user_id=str(row[1]),
        credential_id=str(row[2]),
        public_key=str(row[3]),
        sign_count=int(row[4] or 0),
        transports=transports,
        name=str(row[6] or "Passkey"),
        aaguid=str(row[7]) if row[7] else None,
        created_at=row[8],
        last_used_at=row[9],
    )


def list_user_passkeys(user_id: str) -> list[PasskeyRecord]:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT id, user_id, credential_id, public_key, sign_count,
                   transports_json, name, aaguid, created_at, last_used_at
            FROM user_passkeys
            WHERE user_id = %s
            ORDER BY created_at DESC
            """,
            (user_id,),
        ).fetchall()
    return [_row_to_passkey(row) for row in rows]


def count_user_passkeys(user_id: str) -> int:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            "SELECT COUNT(*) FROM user_passkeys WHERE user_id = %s",
            (user_id,),
        ).fetchone()
    return int(row[0]) if row else 0


def get_passkey_by_credential_id(credential_id: str) -> PasskeyRecord | None:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT id, user_id, credential_id, public_key, sign_count,
                   transports_json, name, aaguid, created_at, last_used_at
            FROM user_passkeys
            WHERE credential_id = %s
            """,
            (credential_id,),
        ).fetchone()
    return _row_to_passkey(row) if row else None


def create_user_passkey(
    *,
    user_id: str,
    credential_id: str,
    public_key: str,
    sign_count: int = 0,
    transports: list[str] | None = None,
    name: str = "Passkey",
    aaguid: str | None = None,
) -> PasskeyRecord:
    _require_postgres()
    cleaned_name = (name or "").strip()[:100] or "Passkey"
    transports_json = json.dumps(list(transports or []))
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            INSERT INTO user_passkeys
                (user_id, credential_id, public_key, sign_count, transports_json, name, aaguid)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id, user_id, credential_id, public_key, sign_count,
                      transports_json, name, aaguid, created_at, last_used_at
            """,
            (user_id, credential_id, public_key, int(sign_count), transports_json, cleaned_name, aaguid),
        ).fetchone()
        conn.commit()
    assert row is not None
    return _row_to_passkey(row)


def update_passkey_sign_count(passkey_id: str, sign_count: int) -> None:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE user_passkeys
            SET sign_count = %s, last_used_at = now()
            WHERE id = %s
            """,
            (int(sign_count), passkey_id),
        )
        conn.commit()


def delete_user_passkey(user_id: str, passkey_id: str) -> bool:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            "DELETE FROM user_passkeys WHERE id = %s AND user_id = %s",
            (passkey_id, user_id),
        )
        conn.commit()
        return cur.rowcount > 0


def delete_all_user_passkeys(user_id: str) -> int:
    _require_postgres()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            "DELETE FROM user_passkeys WHERE user_id = %s",
            (user_id,),
        )
        conn.commit()
        return int(cur.rowcount or 0)


def create_webauthn_challenge(
    *,
    challenge_b64: str,
    kind: str,
    user_id: str | None = None,
    email: str | None = None,
    ttl_minutes: int = WEBAUTHN_CHALLENGE_TTL_MINUTES,
) -> datetime:
    _require_postgres()
    digest = _hash_challenge(challenge_b64)
    expires_at = datetime.now(UTC) + timedelta(minutes=max(1, int(ttl_minutes)))
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            "DELETE FROM webauthn_challenges WHERE expires_at < now()"
        )
        conn.execute(
            """
            INSERT INTO webauthn_challenges (challenge_hash, kind, user_id, email, expires_at)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (challenge_hash) DO UPDATE
                SET kind = EXCLUDED.kind,
                    user_id = EXCLUDED.user_id,
                    email = EXCLUDED.email,
                    expires_at = EXCLUDED.expires_at,
                    consumed_at = NULL
            """,
            (digest, kind, user_id, (email or "").strip().lower() or None, expires_at),
        )
        conn.commit()
    return expires_at


def consume_webauthn_challenge(
    *,
    challenge_b64: str,
    kind: str,
    user_id: str | None = None,
) -> dict[str, Any] | None:
    """Atomically consume a single-use WebAuthn challenge if valid and unexpired."""
    _require_postgres()
    digest = _hash_challenge(challenge_b64)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        if user_id is not None:
            row = conn.execute(
                """
                UPDATE webauthn_challenges
                SET consumed_at = now()
                WHERE challenge_hash = %s
                  AND kind = %s
                  AND user_id = %s
                  AND consumed_at IS NULL
                  AND expires_at > now()
                RETURNING challenge_hash, kind, user_id, email, expires_at
                """,
                (digest, kind, user_id),
            ).fetchone()
        else:
            row = conn.execute(
                """
                UPDATE webauthn_challenges
                SET consumed_at = now()
                WHERE challenge_hash = %s
                  AND kind = %s
                  AND consumed_at IS NULL
                  AND expires_at > now()
                RETURNING challenge_hash, kind, user_id, email, expires_at
                """,
                (digest, kind),
            ).fetchone()
        conn.commit()
    if row is None:
        return None
    return {
        "challenge_hash": str(row[0]),
        "kind": str(row[1]),
        "user_id": str(row[2]) if row[2] else None,
        "email": str(row[3]) if row[3] else None,
        "expires_at": row[4],
    }
