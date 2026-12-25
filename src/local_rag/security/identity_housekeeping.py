"""Scheduled housekeeping for expired invitations, login attempts, exchange tokens, and trial users."""

from __future__ import annotations

from api.services.trial_login import purge_expired_trial_users
from local_rag.db.org_invitation_store import purge_expired_invitations
from local_rag.db.social_login_store import purge_stale_social_attempts
from local_rag.db.sso_login_store import purge_stale_sso_attempts
from local_rag.db.user_identity_store import purge_consumed_exchange_tokens
from local_rag.logger import log


def run_identity_housekeeping(*, invitation_retention_days: int = 30) -> dict[str, int]:
    """Purge stale identity records and return counts per category."""
    invitations = purge_expired_invitations(older_than_days=invitation_retention_days)
    sso_counts = purge_stale_sso_attempts()
    social_attempts = purge_stale_social_attempts()
    exchange_tokens = purge_consumed_exchange_tokens()
    trial_users = purge_expired_trial_users()
    summary = {
        "invitations": invitations,
        "sso_attempts": sso_counts["sso_attempts"],
        "saml_assertions": sso_counts["saml_assertions"],
        "social_attempts": social_attempts,
        "exchange_tokens": exchange_tokens,
        "trial_users": trial_users,
    }
    log.info("[identity] Housekeeping completed summary=%s", summary)
    return summary
