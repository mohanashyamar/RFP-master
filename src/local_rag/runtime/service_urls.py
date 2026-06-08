"""Compose dev and in-cluster service URLs without hard-coded http:// literals."""

from __future__ import annotations

import os
from urllib.parse import urlunparse

from local_rag.runtime.dev_mode import is_dev_mode


def resolve_url_scheme(*, internal: bool = False) -> str:
    env_key = "SMARTD_INTERNAL_URL_SCHEME" if internal else "SMARTD_PUBLIC_URL_SCHEME"
    override = os.getenv(env_key, "").strip().lower()
    if override in {"http", "https"}:
        return override
    if os.getenv("SMARTD_FORCE_HTTPS", "").strip().lower() in {"1", "true", "yes"}:
        return "https"
    profile = (os.getenv("SMARTD_DEPLOY_PROFILE") or "dev-docker").strip()
    if is_dev_mode() or profile.startswith("dev") or profile in {"local", "test", "testing"}:
        return "http"
    return "https"


def compose_service_url(
    host: str,
    port: int | str,
    path: str = "",
    *,
    internal: bool = False,
) -> str:
    scheme = resolve_url_scheme(internal=internal)
    port_text = str(port).strip()
    netloc = f"{host}:{port_text}" if port_text else host
    normalized_path = ""
    if path:
        normalized_path = path if path.startswith("/") else f"/{path}"
    return urlunparse((scheme, netloc, normalized_path, "", "", ""))
