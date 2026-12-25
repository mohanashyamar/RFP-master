"""Environment-backed social sign-in providers."""

from __future__ import annotations

import os
from dataclasses import dataclass

SOCIAL_PROVIDERS = ("google", "microsoft", "github", "apple")

_LABELS = {
    "google": "Google",
    "microsoft": "Microsoft",
    "github": "GitHub",
    "apple": "Apple",
}


@dataclass(frozen=True)
class SocialProviderConfig:
    provider: str
    label: str
    client_id: str
    client_secret: str
    discovery_url: str
    scopes: str
    uses_oidc: bool


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def _apple_private_key() -> str:
    return _env("APPLE_OAUTH_PRIVATE_KEY").replace("\\n", "\n")


def social_provider_config(provider: str) -> SocialProviderConfig | None:
    """Return config when every required credential is present."""
    name = (provider or "").strip().lower()
    if name == "google":
        client_id = _env("GOOGLE_OAUTH_CLIENT_ID")
        secret = _env("GOOGLE_OAUTH_CLIENT_SECRET")
        if not client_id or not secret:
            return None
        return SocialProviderConfig(
            provider=name,
            label=_LABELS[name],
            client_id=client_id,
            client_secret=secret,
            discovery_url="https://accounts.google.com",
            scopes="openid email profile",
            uses_oidc=True,
        )
    if name == "microsoft":
        client_id = _env("MICROSOFT_OAUTH_CLIENT_ID")
        secret = _env("MICROSOFT_OAUTH_CLIENT_SECRET")
        if not client_id or not secret:
            return None
        tenant = _env("MICROSOFT_OAUTH_TENANT") or "common"
        return SocialProviderConfig(
            provider=name,
            label=_LABELS[name],
            client_id=client_id,
            client_secret=secret,
            discovery_url=f"https://login.microsoftonline.com/{tenant}/v2.0",
            scopes="openid profile email User.Read",
            uses_oidc=True,
        )
    if name == "github":
        client_id = _env("GITHUB_OAUTH_CLIENT_ID")
        secret = _env("GITHUB_OAUTH_CLIENT_SECRET")
        if not client_id or not secret:
            return None
        return SocialProviderConfig(
            provider=name,
            label=_LABELS[name],
            client_id=client_id,
            client_secret=secret,
            discovery_url="",
            scopes="read:user user:email",
            uses_oidc=False,
        )
    if name == "apple":
        client_id = _env("APPLE_OAUTH_CLIENT_ID")
        team_id = _env("APPLE_OAUTH_TEAM_ID")
        key_id = _env("APPLE_OAUTH_KEY_ID")
        private_key = _apple_private_key()
        if not client_id or not team_id or not key_id or not private_key:
            return None
        return SocialProviderConfig(
            provider=name,
            label=_LABELS[name],
            client_id=client_id,
            client_secret="",
            discovery_url="https://appleid.apple.com",
            scopes="openid name email",
            uses_oidc=True,
        )
    return None


def list_social_providers() -> list[dict[str, object]]:
    providers = []
    for name in SOCIAL_PROVIDERS:
        configured = social_provider_config(name) is not None
        providers.append(
            {
                "id": name,
                "label": _LABELS[name],
                "enabled": configured,
            }
        )
    return providers
