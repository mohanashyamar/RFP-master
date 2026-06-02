"""
api/routes/environment.py
-------------------------
Optional capability probe — soft warnings only, never blocks enterprise stacks.
"""

from __future__ import annotations

import os
import platform

from fastapi import APIRouter

from local_rag.compatibility.stacks import load_search_stacks
from local_rag.runtime.chroma_status import chroma_deployment_info

router = APIRouter(prefix="/api/environment", tags=["environment"])


def _estimate_ram_gb() -> float | None:
    try:
        import psutil
        return round(psutil.virtual_memory().total / (1024 ** 3), 1)
    except ImportError:
        return None


def _manager_cache_max() -> int:
    raw = os.getenv("LOCAL_RAG_MANAGER_CACHE_MAX", "3").strip()
    if not raw.isdigit():
        return 3
    return max(1, min(int(raw), 64))


@router.get("/capabilities")
async def get_capabilities() -> dict:
    ram_gb = _estimate_ram_gb()
    stacks = load_search_stacks()
    warnings: list[dict[str, str]] = []
    if ram_gb is not None:
        for stack_id, spec in stacks.items():
            min_ram = spec.min_recommended_ram_gb
            if min_ram is not None and ram_gb < min_ram:
                warnings.append({
                    "stack_id": stack_id,
                    "message": (
                        f"{spec.label} works best with {min_ram:g} GB RAM or more. "
                        f"This machine reports about {ram_gb:g} GB. You can continue anyway."
                    ),
                })
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    llm_configured = bool(provider) and (
        provider == "ollama" or bool(os.getenv("LLM_API_KEY", "").strip())
    )
    return {
        "platform": platform.system(),
        "ram_gb": ram_gb,
        "warnings": warnings,
        "blocks_any_stack": False,
        "llm_configured": llm_configured,
        "manager_cache_max": _manager_cache_max(),
        "chroma": chroma_deployment_info(),
    }
