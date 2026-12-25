"""Short-lived single-use pending actions for social account linking and email verification."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.security.social_providers import SOCIAL_PROVIDERS

KIND_LINK_EXISTING = "link_existing"
KIND_VERIFY_EMAIL = "verify_email"
VALID_KINDS = frozenset({KIND_LINK_EXISTING, KIND_VERIFY_EMAIL})
VALID_INTENTS = frozenset({"login", "signup"})

PENDING_ACTION_TTL = timedelta(minutes=10)


@dataclass(frozen=True)
class SocialPendingAction:
    kind: str
    provider: str
    subject: str
    email: str | None
    display_name: str
    target_user_id: str | None
    invite_id: str | None
    return_to: str | None
    expires_at: datetime
    intent: str = "login"
    terms_version: str | None = None


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise RuntimeError("Social pending actions require PROJECT_STORE=postgres.")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _normalize_intent(intent: str | None) -> str:
    cleaned = (intent or "login").strip().lower()
    if cleaned not in VALID_INTENTS:
        raise ValueError(f"Unsupported social intent: {intent!r}")
    return cleaned


def _row_to_action(row: tuple[object, ...]) -> SocialPendingAction:
    raw_intent = str(row[9] or "login").strip().lower() if len(row) > 9 else "login"
    intent = raw_intent if raw_intent in VALID_INTENTS else "login"
    terms_version = str(row[10]).strip() if len(row) > 10 and row[10] else None
    return SocialPendingAction(
        kind=str(row[0]),
        provider=str(row[1]),
        subject=str(row[2]),
        email=str(row[3]) if row[3] else None,
        display_name=str(row[4] or ""),
        target_user_id=str(row[5]) if row[5] else None,
        invite_id=str(row[6]) if row[6] else None,
        return_to=str(row[7]) if row[7] else None,
        expires_at=_as_utc(row[8]),  # type: ignore[arg-type]
        intent=intent,
        terms_version=terms_version,
    )


def create_social_pending_action(
    *,
    kind: str,
    provider: str,
    subject: str,
    email: str | None = None,
    display_name: str = "",
    target_user_id: str | None = None,
    invite_id: str | None = None,
    return_to: str | None = None,
    intent: str = "login",
    terms_version: str | None = None,
) -> str:
    """Create a 10-minute pending social action and return its opaque token."""
    _require_postgres()
    cleaned_kind = (kind or "").strip()
    cleaned_provider = (provider or "").strip().lower()
    cleaned_subject = (subject or "").strip()
    cleaned_intent = _normalize_intent(intent)
    if cleaned_kind not in VALID_KINDS:
        raise ValueError(f"Unsupported pending social action kind: {kind!r}")
    if cleaned_provider not in SOCIAL_PROVIDERS or not cleaned_subject:
        raise ValueError("Pending social action is incomplete.")
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + PENDING_ACTION_TTL
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO social_pending_actions (
                token_hash, kind, provider, subject, email, display_name,
                target_user_id, invite_id, return_to, expires_at, intent, terms_version
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                _hash_token(token),
                cleaned_kind,
                cleaned_provider,
                cleaned_subject,
                (email or "").strip().lower() or None,
                (display_name or "").strip(),
                (target_user_id or "").strip() or None,
                (invite_id or "").strip() or None,
                (return_to or "").strip() or None,
                expires_at,
                cleaned_intent,
                (terms_version or "").strip() or None,
            ),
        )
        conn.commit()
    return token


def get_social_pending_action(token: str, *, kind: str | None = None) -> SocialPendingAction | None:
    """Read an active, unconsumed pending social action without consuming it."""
    _require_postgres()
    cleaned = (token or "").strip()
    if not cleaned:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT kind, provider, subject, email, display_name,
                   target_user_id, invite_id, return_to, expires_at, intent, terms_version
            FROM social_pending_actions
            WHERE token_hash = %s
              AND consumed_at IS NULL
              AND expires_at > now()
            """,
            (_hash_token(cleaned),),
        ).fetchone()
    if row is None:
        return None
    action = _row_to_action(row)
    if kind is not None and action.kind != kind:
        return None
    return action


def consume_social_pending_action(token: str, *, kind: str | None = None) -> SocialPendingAction | None:
    """Atomically mark a pending social action consumed and return it, or None."""
    _require_postgres()
    cleaned = (token or "").strip()
    if not cleaned:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        if kind is not None:
            row = conn.execute(
                """
                UPDATE social_pending_actions
                SET consumed_at = now()
                WHERE token_hash = %s
                  AND kind = %s
                  AND consumed_at IS NULL
                  AND expires_at > now()
                RETURNING kind, provider, subject, email, display_name,
                          target_user_id, invite_id, return_to, expires_at, intent, terms_version
                """,
                (_hash_token(cleaned), kind),
            ).fetchone()
        else:
            row = conn.execute(
                """
                UPDATE social_pending_actions
                SET consumed_at = now()
                WHERE token_hash = %s
                  AND consumed_at IS NULL
                  AND expires_at > now()
                RETURNING kind, provider, subject, email, display_name,
                          target_user_id, invite_id, return_to, expires_at, intent, terms_version
                """,
                (_hash_token(cleaned),),
            ).fetchone()
        conn.commit()
    if row is None:
        return None
    return _row_to_action(row)
