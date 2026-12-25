"""WebAuthn / FIDO2 passkey registration, authentication, and management service."""

from __future__ import annotations

from local_rag.branding import app_display_name

import base64
import json
import os
from typing import Any
from urllib.parse import urlparse

import webauthn
from fastapi import HTTPException, Request
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, options_to_json
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from local_rag.db.passkey_store import (
    CHALLENGE_KIND_LOGIN,
    CHALLENGE_KIND_REGISTER,
    PasskeyRecord,
    consume_webauthn_challenge,
    create_user_passkey,
    create_webauthn_challenge,
    delete_user_passkey,
    get_passkey_by_credential_id,
    list_user_passkeys,
    update_passkey_sign_count,
)
from local_rag.db.social_login_store import list_user_social_identities
from local_rag.logger import log
from local_rag.security.sso_policy import password_login_blocked_for_org
from local_rag.security.user_store import User, get_user_by_id, get_user_org_grants

_LOCAL_DEV_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "testserver"})


def _is_production_env() -> bool:
    raw = (
        os.getenv("ENV")
        or os.getenv("APP_ENV")
        or os.getenv("ENVIRONMENT")
        or ""
    ).strip().lower()
    return raw in {"prod", "production"}


def _is_local_dev_host(host: str) -> bool:
    return (host or "").strip().lower() in _LOCAL_DEV_HOSTS


def resolve_webauthn_rp(request: Request) -> tuple[str, str, str]:
    """Resolve (rp_id, rp_name, expected_origin) with fail-closed production checks.

    In production (ENV/APP_ENV=production), both WEBAUTHN_ORIGIN and WEBAUTHN_RP_ID
    must be explicitly configured. Outside production, Origin/Host fallback is allowed
    only for local development hosts (localhost / 127.0.0.1 / ::1 / testserver).
    """
    origin_env = os.getenv("WEBAUTHN_ORIGIN", "").strip().rstrip("/")
    rp_id_env = os.getenv("WEBAUTHN_RP_ID", "").strip()
    rp_name = os.getenv("WEBAUTHN_RP_NAME", "").strip() or app_display_name()
    is_prod = _is_production_env()

    if is_prod and (not origin_env or not rp_id_env):
        log.error(
            "[security] WebAuthn misconfigured in production: WEBAUTHN_ORIGIN and WEBAUTHN_RP_ID are required."
        )
        raise HTTPException(
            status_code=503,
            detail="Passkey authentication is not configured for this environment.",
        )

    if origin_env:
        origin = origin_env
    else:
        req_origin = (request.headers.get("origin") or "").strip().rstrip("/")
        if req_origin:
            candidate_origin = req_origin
        else:
            scheme = request.url.scheme or "http"
            host = request.headers.get("host") or request.url.netloc or "localhost"
            candidate_origin = f"{scheme}://{host}".rstrip("/")

        parsed_candidate = urlparse(candidate_origin)
        candidate_host = (parsed_candidate.hostname or "").strip().lower()
        if parsed_candidate.scheme not in {"http", "https"} or not _is_local_dev_host(candidate_host):
            log.warning(
                "[security] Rejecting WebAuthn fallback origin %r: WEBAUTHN_ORIGIN must be explicitly set.",
                candidate_origin,
            )
            raise HTTPException(
                status_code=503,
                detail="WEBAUTHN_ORIGIN must be explicitly configured for non-localhost origins.",
            )
        origin = candidate_origin

    if rp_id_env:
        rp_id = rp_id_env
    else:
        parsed = urlparse(origin)
        rp_id = (parsed.hostname or "").strip().lower()
        if not rp_id:
            raise HTTPException(
                status_code=503,
                detail="WEBAUTHN_RP_ID could not be resolved.",
            )

    return rp_id, rp_name, origin


def _extract_client_challenge_b64(credential: dict[str, Any]) -> str:
    response_obj = credential.get("response") or {}
    client_data_b64 = response_obj.get("clientDataJSON") or ""
    if not isinstance(client_data_b64, str) or not client_data_b64:
        raise HTTPException(status_code=400, detail="Missing WebAuthn clientDataJSON.")
    try:
        padded = client_data_b64 + "=" * (-len(client_data_b64) % 4)
        client_data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        challenge = client_data.get("challenge")
        if not isinstance(challenge, str) or not challenge:
            raise ValueError("missing challenge")
        return challenge
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid WebAuthn clientDataJSON.") from exc


def _to_descriptors(records: list[PasskeyRecord]) -> list[PublicKeyCredentialDescriptor]:
    descriptors: list[PublicKeyCredentialDescriptor] = []
    for rec in records:
        transports: list[AuthenticatorTransport] = []
        for item in rec.transports:
            try:
                transports.append(AuthenticatorTransport(item))
            except ValueError:
                continue
        descriptors.append(
            PublicKeyCredentialDescriptor(
                id=base64url_to_bytes(rec.credential_id),
                transports=transports or None,
            )
        )
    return descriptors


def _user_is_all_force_sso(user: User) -> bool:
    if user.is_platform_admin:
        return False
    grants = get_user_org_grants(user.id)
    if not grants:
        return False
    return all(password_login_blocked_for_org(grant.org_id) for grant in grants)


def list_passkeys_payload(user: User) -> dict[str, Any]:
    records = list_user_passkeys(user.id)
    return {
        "passkeys": [
            {
                "id": rec.id,
                "name": rec.name,
                "credential_id": rec.credential_id,
                "transports": rec.transports,
                "aaguid": rec.aaguid,
                "created_at": rec.created_at.isoformat() if rec.created_at else None,
                "last_used_at": rec.last_used_at.isoformat() if rec.last_used_at else None,
            }
            for rec in records
        ]
    }


def start_passkey_registration(user: User, request: Request) -> dict[str, Any]:
    rp_id, rp_name, _origin = resolve_webauthn_rp(request)
    existing = list_user_passkeys(user.id)
    options = webauthn.generate_registration_options(
        rp_id=rp_id,
        rp_name=rp_name,
        user_id=user.id.encode("utf-8"),
        user_name=user.email,
        user_display_name=(user.display_name or user.email),
        exclude_credentials=_to_descriptors(existing),
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    challenge_b64 = bytes_to_base64url(options.challenge)
    create_webauthn_challenge(
        challenge_b64=challenge_b64,
        kind=CHALLENGE_KIND_REGISTER,
        user_id=user.id,
        email=user.email,
    )
    return {"options": json.loads(options_to_json(options))}


def finish_passkey_registration(
    *,
    user: User,
    credential: dict[str, Any],
    name: str | None,
    request: Request,
) -> dict[str, Any]:
    rp_id, _rp_name, origin = resolve_webauthn_rp(request)
    challenge_b64 = _extract_client_challenge_b64(credential)
    consumed = consume_webauthn_challenge(
        challenge_b64=challenge_b64,
        kind=CHALLENGE_KIND_REGISTER,
        user_id=user.id,
    )
    if consumed is None:
        raise HTTPException(
            status_code=400,
            detail="Passkey registration challenge has expired or was already used. Try again.",
        )

    try:
        verified = webauthn.verify_registration_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(challenge_b64),
            expected_rp_id=rp_id,
            expected_origin=origin,
            require_user_verification=True,
        )
    except Exception as exc:
        log.warning("[passkeys] Registration verification failed user_id=%s: %s", user.id, exc)
        raise HTTPException(status_code=400, detail="Could not verify passkey registration.") from exc

    cred_id_b64 = bytes_to_base64url(verified.credential_id)
    if get_passkey_by_credential_id(cred_id_b64) is not None:
        raise HTTPException(status_code=409, detail="This passkey is already registered.")

    pub_key_b64 = bytes_to_base64url(verified.credential_public_key)
    raw_transports = (credential.get("response") or {}).get("transports") or []
    transports = [str(t) for t in raw_transports if isinstance(t, str)]
    record = create_user_passkey(
        user_id=user.id,
        credential_id=cred_id_b64,
        public_key=pub_key_b64,
        sign_count=int(verified.sign_count or 0),
        transports=transports,
        name=(name or "").strip() or "Passkey",
        aaguid=str(verified.aaguid) if getattr(verified, "aaguid", None) else None,
    )
    log.info("[passkeys] Registered passkey user_id=%s passkey_id=%s", user.id, record.id)
    return {
        "passkey": {
            "id": record.id,
            "name": record.name,
            "credential_id": record.credential_id,
            "transports": record.transports,
            "created_at": record.created_at.isoformat() if record.created_at else None,
        }
    }


def remove_passkey(user: User, passkey_id: str) -> dict[str, Any]:
    passkeys = list_user_passkeys(user.id)
    if not any(rec.id == passkey_id for rec in passkeys):
        raise HTTPException(status_code=404, detail="Passkey not found.")

    has_password = bool(user.password_login_enabled and user.password_hash)
    social_count = len(list_user_social_identities(user.id))
    remaining_passkeys = len(passkeys) - 1
    if not has_password and social_count == 0 and remaining_passkeys <= 0:
        raise HTTPException(
            status_code=400,
            detail="Add a password, another passkey, or a connected account before removing this passkey.",
        )

    delete_user_passkey(user.id, passkey_id)
    log.info("[passkeys] Deleted passkey user_id=%s passkey_id=%s", user.id, passkey_id)
    return {"deleted": passkey_id}


def start_passkey_login(email_hint: str | None, request: Request) -> dict[str, Any]:
    """Return uniform discoverable-credential options with zero account enumeration."""
    rp_id, _rp_name, _origin = resolve_webauthn_rp(request)
    cleaned_email = (email_hint or "").strip().lower() or None

    # Always return discoverable-credential options (allow_credentials=None) so
    # account existence and registered credential IDs are never leaked by email.
    options = webauthn.generate_authentication_options(
        rp_id=rp_id,
        allow_credentials=None,
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    challenge_b64 = bytes_to_base64url(options.challenge)
    create_webauthn_challenge(
        challenge_b64=challenge_b64,
        kind=CHALLENGE_KIND_LOGIN,
        email=cleaned_email,
    )
    return {"options": json.loads(options_to_json(options))}


def finish_passkey_login_with_uv(credential: dict[str, Any], request: Request) -> tuple[User, bool]:
    """Verify passkey assertion with UV required and return (user, user_verified)."""
    rp_id, _rp_name, origin = resolve_webauthn_rp(request)
    challenge_b64 = _extract_client_challenge_b64(credential)
    consumed = consume_webauthn_challenge(
        challenge_b64=challenge_b64,
        kind=CHALLENGE_KIND_LOGIN,
    )
    if consumed is None:
        raise HTTPException(
            status_code=401,
            detail="Passkey sign-in challenge has expired or was already used. Start sign-in again.",
        )

    cred_id = str(credential.get("id") or credential.get("rawId") or "").strip()
    if not cred_id:
        raise HTTPException(status_code=401, detail="Invalid passkey credential.")

    record = get_passkey_by_credential_id(cred_id)
    if record is None:
        raise HTTPException(status_code=401, detail="Passkey not recognized. Sign in with another method.")

    user = get_user_by_id(record.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    if _user_is_all_force_sso(user):
        raise HTTPException(
            status_code=403,
            detail="Your organization requires Single Sign-On. Use your organization sign-in link.",
        )

    try:
        verified = webauthn.verify_authentication_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(challenge_b64),
            expected_rp_id=rp_id,
            expected_origin=origin,
            credential_public_key=base64url_to_bytes(record.public_key),
            credential_current_sign_count=record.sign_count,
            require_user_verification=True,
        )
    except Exception as exc:
        log.warning("[passkeys] Assertion verification failed user_id=%s: %s", user.id, exc)
        raise HTTPException(status_code=401, detail="Passkey verification failed.") from exc

    uv_satisfied = bool(getattr(verified, "user_verified", True))
    update_passkey_sign_count(record.id, int(verified.new_sign_count or record.sign_count))
    log.info(
        "[passkeys] Login verified user_id=%s passkey_id=%s uv=%s",
        user.id,
        record.id,
        uv_satisfied,
    )
    return user, uv_satisfied


def finish_passkey_login(credential: dict[str, Any], request: Request) -> User:
    user, _uv = finish_passkey_login_with_uv(credential, request)
    return user
