"""RFC 6238 TOTP helpers (no external dependency)."""

from __future__ import annotations

import base64
import hmac
import secrets
import struct
import time
from urllib.parse import quote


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


def verify_totp_code(secret_b32: str, code: str, *, window: int = 1) -> bool:
    candidate = (code or "").strip()
    if not candidate.isdigit() or len(candidate) != 6:
        return False
    now = int(time.time())
    period = 30
    current_counter = now // period
    for offset in range(-window, window + 1):
        if totp_code(secret_b32, when=(current_counter + offset) * period) == candidate:
            return True
    return False


def provisioning_uri(*, secret_b32: str, account: str, issuer: str = "RAG Studio") -> str:
    label = quote(f"{issuer}:{account}")
    secret = quote(secret_b32)
    issuer_q = quote(issuer)
    return f"otpauth://totp/{label}?secret={secret}&issuer={issuer_q}&algorithm=SHA1&digits=6&period=30"
