"""k-Anonymity Have I Been Pwned (HIBP) breached-password check.

Only the first 5 hex characters of the password's SHA-1 hash are ever sent
to the Pwned Passwords range API; the full password and full hash never leave
the server. Fails open with a warning log on network errors or timeouts so an
upstream HIBP outage never locks legitimate users out.
"""

from __future__ import annotations

import hashlib
import os

import httpx

from local_rag.logger import log

HIBP_RANGE_URL_TEMPLATE = "https://api.pwnedpasswords.com/range/{prefix}"
HIBP_DEFAULT_TIMEOUT_SECONDS = 2.5
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})


def is_breached_password_check_enabled() -> bool:
    """Return True unless AUTH_BREACHED_PASSWORD_CHECK_ENABLED is explicitly disabled."""
    raw = os.getenv("AUTH_BREACHED_PASSWORD_CHECK_ENABLED", "true").strip().lower()
    return raw not in _FALSE_VALUES


def check_password_breached(
    password: str,
    *,
    timeout: float = HIBP_DEFAULT_TIMEOUT_SECONDS,
) -> bool:
    """Return True if *password* appears in the HIBP Pwned Passwords corpus.

    Fails open (returns False) when disabled or on network/timeout errors.
    """
    if not password or not is_breached_password_check_enabled():
        return False

    sha1_hex = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    prefix, suffix = sha1_hex[:5], sha1_hex[5:]

    try:
        response = httpx.get(
            HIBP_RANGE_URL_TEMPLATE.format(prefix=prefix),
            headers={
                "Add-Padding": "true",
                "User-Agent": "local-rag-auth-security",
            },
            timeout=timeout,
        )
        if response.status_code != 200:
            log.warning("[hibp] Range API returned status=%s; failing open", response.status_code)
            return False
    except Exception as exc:
        log.warning("[hibp] Range API request failed (%s); failing open", exc)
        return False

    for line in response.text.splitlines():
        if ":" not in line:
            continue
        candidate_suffix, _, count_str = line.partition(":")
        if candidate_suffix.strip().upper() == suffix:
            try:
                return int(count_str.strip()) > 0
            except ValueError:
                return True
    return False
