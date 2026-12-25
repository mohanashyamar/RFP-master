"""At-rest AES-256-GCM encryption and strict redaction for connector credentials."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from typing import Any, Iterable

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from local_rag import config
from local_rag.runtime.dev_mode import is_dev_mode

CONN_ENC_PREFIX = "conn_enc:v1:"
_NONCE_BYTES = 12
_DEV_FALLBACK_SEED = "smartd-connector-credentials-dev-key-v1"

_SENSITIVE_KEY_TOKENS = (
    "token",
    "secret",
    "key",
    "password",
    "passwd",
    "auth",
    "credential",
    "cookie",
    "bearer",
    "private",
)


class ConnectorCredentialError(RuntimeError):
    """Raised when connector credentials cannot be encrypted or decrypted."""


def _derive_encryption_key() -> bytes:
    """Resolve a 32-byte AES-256-GCM key for connector credential encryption."""
    db_key_raw = str(getattr(config, "SMARTD_DB_ENCRYPTION_KEY", "") or "").strip()
    if not db_key_raw:
        db_key_raw = os.getenv("SMARTD_DB_ENCRYPTION_KEY", "").strip()
    if db_key_raw:
        try:
            decoded = base64.b64decode(db_key_raw, validate=True)
            if len(decoded) == 32:
                return hmac.new(decoded, b"smartd-connector-creds-v1", hashlib.sha256).digest()
        except Exception as exc:
            raise ConnectorCredentialError("SMARTD_DB_ENCRYPTION_KEY is invalid base64.") from exc

    for env_name in ("SMARTD_CONNECTOR_SECRET_KEY", "JWT_SECRET_KEY"):
        raw = os.getenv(env_name, "").strip()
        if raw:
            return hmac.new(raw.encode("utf-8"), b"smartd-connector-creds-v1", hashlib.sha256).digest()

    if is_dev_mode() or os.getenv("PYTEST_CURRENT_TEST"):
        return hashlib.sha256(_DEV_FALLBACK_SEED.encode("utf-8")).digest()

    raise ConnectorCredentialError(
        "Connector credential encryption requires SMARTD_DB_ENCRYPTION_KEY, "
        "SMARTD_CONNECTOR_SECRET_KEY, or JWT_SECRET_KEY."
    )


def encrypt_credentials(credentials: dict[str, Any] | None) -> str:
    """Encrypt a credentials dict into an authenticated conn_enc:v1: blob."""
    clean = {str(k): v for k, v in (credentials or {}).items() if v is not None and str(v) != ""}
    if not clean:
        return ""
    key = _derive_encryption_key()
    nonce = os.urandom(_NONCE_BYTES)
    plaintext = json.dumps(clean, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, None)
    blob = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{CONN_ENC_PREFIX}{blob}"


def decrypt_credentials(stored: str | None) -> dict[str, Any]:
    """Decrypt a stored conn_enc:v1: blob back into a credentials dict."""
    raw_str = (stored or "").strip()
    if not raw_str:
        return {}
    if not raw_str.startswith(CONN_ENC_PREFIX):
        raise ConnectorCredentialError("Stored connector credentials are not in encrypted format.")
    payload = raw_str[len(CONN_ENC_PREFIX) :]
    try:
        raw = base64.urlsafe_b64decode(payload.encode("ascii"))
    except Exception as exc:
        raise ConnectorCredentialError("Corrupt encrypted connector credentials encoding.") from exc
    if len(raw) <= _NONCE_BYTES:
        raise ConnectorCredentialError("Encrypted connector credentials payload is too short.")
    nonce, ciphertext = raw[:_NONCE_BYTES], raw[_NONCE_BYTES:]
    key = _derive_encryption_key()
    try:
        plain = AESGCM(key).decrypt(nonce, ciphertext, None).decode("utf-8")
        data = json.loads(plain)
    except Exception as exc:
        raise ConnectorCredentialError("Failed to decrypt connector credentials.") from exc
    if not isinstance(data, dict):
        raise ConnectorCredentialError("Decrypted connector credentials must be a JSON object.")
    return data


def _mask_secret_value(value: Any) -> str:
    text = str(value or "")
    if not text:
        return ""
    if len(text) <= 8:
        return "••••••••"
    return f"••••{text[-4:]}"


def redact_credentials(credentials: dict[str, Any] | None) -> dict[str, str]:
    """Return a strictly redacted view of credentials safe for API responses and logs."""
    if not isinstance(credentials, dict):
        return {}
    masked: dict[str, str] = {}
    for key, value in credentials.items():
        if value is None or str(value) == "":
            continue
        masked[str(key)] = _mask_secret_value(value)
    return masked


def redact_config_secrets(cfg: dict[str, Any] | None) -> dict[str, Any]:
    """Mask any accidentally embedded secret-looking keys in a config dict."""
    if not isinstance(cfg, dict):
        return {}
    out: dict[str, Any] = {}
    for key, value in cfg.items():
        lower_key = str(key).lower()
        if any(tok in lower_key for tok in _SENSITIVE_KEY_TOKENS):
            out[str(key)] = _mask_secret_value(value)
        elif isinstance(value, dict):
            out[str(key)] = redact_config_secrets(value)
        else:
            out[str(key)] = value
    return out


def redact_secrets_from_text(text: str, secrets: Iterable[Any]) -> str:
    """Scrub raw credential values from error messages or log lines."""
    out = str(text or "")
    for secret in secrets:
        s = str(secret or "").strip()
        if len(s) >= 4 and s in out:
            out = out.replace(s, "[REDACTED]")
    return out
