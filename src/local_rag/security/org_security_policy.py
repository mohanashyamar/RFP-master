"""Password policy resolution and validation."""

from __future__ import annotations

import re

from local_rag.db.org_security_config_store import default_org_security_config, get_org_security_config
from local_rag.db.org_security_config_types import OrgSecurityConfigRow

_SPECIAL_CHARS = re.compile(r"[^A-Za-z0-9]")


def resolve_org_security_policy(org_id: str | None) -> OrgSecurityConfigRow:
    oid = (org_id or "").strip()
    if not oid:
        return default_org_security_config("")
    row = get_org_security_config(oid)
    if row is None:
        return default_org_security_config(oid)
    return row


def merge_strictest_security_policies(policies: list[OrgSecurityConfigRow]) -> OrgSecurityConfigRow:
    if not policies:
        return default_org_security_config("")
    return OrgSecurityConfigRow(
        org_id="",
        password_min_length=max(policy.password_min_length for policy in policies),
        password_require_numbers=any(policy.password_require_numbers for policy in policies),
        password_require_uppercase=any(policy.password_require_uppercase for policy in policies),
        password_require_special=any(policy.password_require_special for policy in policies),
        password_max_age_days=(
            min(max_ages) if (max_ages := [p.password_max_age_days for p in policies if p.password_max_age_days is not None]) else None
        ),
        mfa_required=any(policy.mfa_required for policy in policies),
        session_timeout_minutes=min(policy.session_timeout_minutes for policy in policies),
    )


def validate_password_against_policy(plain_password: str, policy: OrgSecurityConfigRow) -> None:
    password = plain_password or ""
    issues: list[str] = []
    if len(password) < policy.password_min_length:
        issues.append(f"Password must be at least {policy.password_min_length} characters.")
    if policy.password_require_numbers and not re.search(r"\d", password):
        issues.append("Password must include a number.")
    if policy.password_require_uppercase and not re.search(r"[A-Z]", password):
        issues.append("Password must include an uppercase letter.")
    if policy.password_require_special and not _SPECIAL_CHARS.search(password):
        issues.append("Password must include a special character.")
    if issues:
        raise ValueError(" ".join(issues))


def validate_password_for_org_ids(plain_password: str, org_ids: list[str]) -> None:
    policies = [resolve_org_security_policy(org_id) for org_id in org_ids if (org_id or "").strip()]
    if not policies:
        validate_password_against_policy(plain_password, default_org_security_config(""))
        return
    validate_password_against_policy(plain_password, merge_strictest_security_policies(policies))


def effective_org_security_payload(org_id: str) -> dict[str, object]:
    row = get_org_security_config(org_id)
    policy = resolve_org_security_policy(org_id)
    return {
        "org_id": (org_id or "").strip(),
        "configured": row is not None,
        "password_min_length": policy.password_min_length,
        "password_require_numbers": policy.password_require_numbers,
        "password_require_uppercase": policy.password_require_uppercase,
        "password_require_special": policy.password_require_special,
        "password_max_age_days": policy.password_max_age_days,
        "mfa_required": policy.mfa_required,
        "session_timeout_minutes": policy.session_timeout_minutes,
    }
