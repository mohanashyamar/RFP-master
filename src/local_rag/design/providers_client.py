"""Live model list fetch for builder credentials (kernel-side)."""

from __future__ import annotations

import httpx

TIMEOUT = 8.0


def detect_provider(base_url: str) -> str:
    url = base_url.lower().rstrip("/")
    if "localhost:11434" in url or "ollama" in url:
        return "ollama"
    if "api.openai.com" in url:
        return "openai"
    if "generativelanguage.googleapis.com" in url:
        return "gemini"
    return "openai_compatible"


async def fetch_openai_compatible_models(base_url: str, api_key: str) -> list[str]:
    url = base_url.rstrip("/") + "/models"
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    models = data.get("data") or data.get("models") or []
    names: list[str] = []
    for item in models:
        if isinstance(item, dict) and item.get("id"):
            names.append(str(item["id"]))
        elif isinstance(item, str):
            names.append(item)
    return sorted(set(names))
