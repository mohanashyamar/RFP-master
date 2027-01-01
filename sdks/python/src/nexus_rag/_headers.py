"""Auth and tenant headers used by the Nexus RAG API."""

from __future__ import annotations


def build_headers(
    *,
    api_key: str | None,
    access_token: str | None,
    org_id: str | None,
    extra: dict[str, str] | None = None,
    json_body: bool = False,
) -> dict[str, str]:
    headers: dict[str, str] = {"Accept": "application/json"}
    if json_body:
        headers["Content-Type"] = "application/json"
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    elif api_key:
        headers["X-API-Key"] = api_key
    if org_id:
        headers["X-Org-Id"] = org_id
    if extra:
        headers.update(extra)
    return headers
