"""Types for per-organization security policy."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

DEFAULT_PASSWORD_MIN_LENGTH = 15
MFA_PASSWORD_MIN_LENGTH = 8
DEFAULT_SESSION_TIMEOUT_MINUTES = 10080


@dataclass(frozen=True)
class OrgSecurityConfigRow:
    org_id: str
    password_min_length: int = DEFAULT_PASSWORD_MIN_LENGTH
    password_require_numbers: bool = False
    password_require_uppercase: bool = False
    password_require_special: bool = False
    password_max_age_days: int | None = None
    mfa_required: bool = False
    session_timeout_minutes: int = DEFAULT_SESSION_TIMEOUT_MINUTES
    updated_at: datetime | None = None
