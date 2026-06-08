"""
api/routes/providers.py
-----------------------
POST /api/providers/models — fetch available models live from any LLM endpoint

Supports:
  - Ollama          (http://localhost:11434)
  - LM Studio       (http://localhost:1234)
  - OpenAI          (https://api.openai.com)
  - Anthropic       (https://api.anthropic.com)
  - Groq            (https://api.groq.com)
  - Google Gemini   (https://generativelanguage.googleapis.com)
  - Generic OpenAI-compatible (vLLM, llama.cpp, koboldcpp, custom)
"""

import httpx
from fastapi import APIRouter

from api.models import ProviderModelsRequest, ProviderModelsResponse
from local_rag.logger import log
from local_rag.security.egress_policy import validate_provider_base_url

# API Route
router = APIRouter(prefix="/api/providers", tags=["providers"])

TIMEOUT = 8.0   # seconds to wait for remote model list


def _detect_provider(base_url: str) -> str:
    """Identify provider type from URL pattern."""
    url = base_url.lower().rstrip("/")
    if "localhost:11434" in url or "ollama" in url:
        return "ollama"
    if "localhost:1234" in url or "lmstudio" in url:
        return "lmstudio"
    if "api.openai.com" in url:
        return "openai"
    if "api.anthropic.com" in url:
        return "anthropic"
    if "api.groq.com" in url:
        return "groq"
    if "generativelanguage.googleapis.com" in url:
        return "gemini"
    return "generic_openai_compatible"


async def _fetch_openai_models(base_url: str, api_key: str) -> list[str]:
    """Fetch models from any OpenAI-compatible endpoint."""
    url     = base_url.rstrip("/") + "/models"
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        return sorted([m["id"] for m in data.get("data", [])])


async def _fetch_ollama_models(base_url: str) -> list[str]:
    """Fetch locally installed Ollama models."""
    # Try OpenAI-compatible /models first (Ollama v0.3+)
    try:
        return await _fetch_openai_models(base_url, api_key="")
    except Exception:
        pass
    # Fall back to Ollama native API
    url = base_url.rstrip("/").replace("/v1", "") + "/api/tags"
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return sorted([m["name"] for m in resp.json().get("models", [])])


async def _fetch_anthropic_models(api_key: str) -> list[str]:
    """Fetch available Claude models from Anthropic."""
    headers = {
        "x-api-key"        : api_key,
        "anthropic-version": "2023-06-01",
    }
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
        resp = await client.get(
            "https://api.anthropic.com/v1/models",
            headers=headers,
        )
        resp.raise_for_status()
        return sorted([m["id"] for m in resp.json().get("data", [])])


async def _fetch_gemini_models(api_key: str) -> list[str]:
    """Fetch available Google Gemini models."""
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
        resp = await client.get(
            f"https://generativelanguage.googleapis.com/v1/models?key={api_key}",
        )
        resp.raise_for_status()
        models = [
            m["name"].replace("models/", "")
            for m in resp.json().get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])
        ]
        return sorted(models)


@router.post(
    "/models",
    response_model=ProviderModelsResponse,
    summary="Fetch available models live from any LLM provider",
)
async def get_provider_models(req: ProviderModelsRequest):
    """
    Dynamically fetches available models from any LLM endpoint.

    Works with:
    - **Cloud providers**: Anthropic, OpenAI, Gemini, Groq (requires API key)
    - **Local servers**: Ollama, LM Studio (no key needed)
    - **Custom servers**: Any vLLM / llama.cpp / koboldcpp server at any URL

    Use the returned model list to populate a model selector in your UI.
    """
    egress = validate_provider_base_url(req.base_url)
    if not egress.allowed:
        return ProviderModelsResponse(
            base_url=req.base_url,
            detected_type="blocked",
            models=[],
            reachable=False,
            error=egress.reason or "URL not allowed.",
        )
    provider = _detect_provider(req.base_url)
    log.info(f"PROVIDERS | base_url='{req.base_url}' | detected='{provider}'")

    models : list[str] = []
    error  : str | None = None

    try:
        if provider == "anthropic":
            models = await _fetch_anthropic_models(req.api_key)
        elif provider == "gemini":
            models = await _fetch_gemini_models(req.api_key)
        elif provider == "ollama":
            models = await _fetch_ollama_models(req.base_url)
        else:
            # OpenAI, Groq, LM Studio, generic OpenAI-compatible, vLLM, etc.
            models = await _fetch_openai_models(req.base_url, req.api_key)
    except httpx.ConnectError:
        error = f"Cannot connect to '{req.base_url}'. Is the server running?"
    except httpx.HTTPStatusError as e:
        error = f"HTTP {e.response.status_code}: {e.response.text[:200]}"
    except Exception as e:
        error = str(e)

    if error:
        log.warning(f"PROVIDERS fetch failed: {error}")

    return ProviderModelsResponse(
        base_url      = req.base_url,
        detected_type = provider,
        models        = models,
        reachable     = (error is None),
        error         = error,
    )


