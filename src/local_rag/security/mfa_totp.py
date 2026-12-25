"""RFC 6238 TOTP and one-time recovery code helpers (no external dependency)."""

from __future__ import annotations

from local_rag.branding import app_display_name

import base64
import hmac
import secrets
import struct
import time
from urllib.parse import quote

_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_totp_secret() -> str:
    raw = secrets.token_bytes(20)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def _counter_bytes(counter: int) -> bytes:
    return struct.pack(">Q", counter)


def totp_code(secret_b32: str, *, when: int | None = None, period: int = 30, digits: int = 6) -> str:
    normalized = (secret_b32 or "").strip().replace(" ", "").upper()
    padding = "=" * ((8 - len(normalized) % 8) % 8)
    key = base64.b32decode(normalized + padding, casefold=True)
    counter = int((when if when is not None else time.time()) // period)
    # RFC 6238 interoperability requires HMAC-SHA1 for standard TOTP codes.
    digest = hmac.new(key, _counter_bytes(counter), digestmod="sha1").digest()
    offset = digest[-1] & 0x0F
    truncated = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(truncated % (10**digits)).zfill(digits)


def verify_totp_code_with_step(
    secret_b32: str,
    code: str,
    *,
    window: int = 1,
    last_accepted_step: int | None = None,
    now_unix: int | None = None,
) -> int | None:
    """Return matched TOTP counter step if valid and strictly newer than last_accepted_step."""
    candidate = (code or "").strip()
    if not candidate.isdigit() or len(candidate) != 6:
        return None
    now = int(now_unix if now_unix is not None else time.time())
    period = 30
    current_counter = now // period
    for offset in range(-window, window + 1):
        step = current_counter + offset
        if last_accepted_step is not None and step <= last_accepted_step:
            continue
        expected = totp_code(secret_b32, when=step * period)
        if hmac.compare_digest(expected, candidate):
            return step
    return None


def verify_totp_code(
    secret_b32: str,
    code: str,
    *,
    window: int = 1,
    last_accepted_step: int | None = None,
) -> bool:
    return (
        verify_totp_code_with_step(
            secret_b32,
            code,
            window=window,
            last_accepted_step=last_accepted_step,
        )
        is not None
    )


def generate_recovery_codes(count: int = 8) -> list[str]:
    """Generate high-entropy one-time recovery codes formatted as XXXX-XXXX-XXXX."""
    codes: list[str] = []
    for _ in range(max(1, count)):
        chars = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(12))
        codes.append(f"{chars[:4]}-{chars[4:8]}-{chars[8:12]}")
    return codes


def normalize_recovery_code(code: str) -> str:
    return "".join(ch for ch in (code or "").strip().upper() if ch.isalnum())


def provisioning_uri(*, secret_b32: str, account: str, issuer: str | None = None) -> str:
    issuer = (issuer or "").strip() or app_display_name()
    label = quote(f"{issuer}:{account}")
    secret = quote(secret_b32)
    issuer_q = quote(issuer)
    return f"otpauth://totp/{label}?secret={secret}&issuer={issuer_q}&algorithm=SHA1&digits=6&period=30"
