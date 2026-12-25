"""
Hugging Face offline / air-gapped flag helpers.

In the RaaS architecture, models run on dedicated model-server containers —
local HF model loading is not used in the API or ingest-worker containers.
These helpers remain for the model-server containers which do load models directly.
"""

from __future__ import annotations

import os

_CONFIGURED = False


def is_hf_offline() -> bool:
    from local_rag import config
    return bool(getattr(config, "HF_OFFLINE", False))


def configure_hf_offline() -> None:
    """Apply offline flags when HF_OFFLINE is enabled, and enforce the no-auto-download policy.

    Unless ``ALLOW_MODEL_AUTO_DOWNLOAD=true``, Hugging Face downloads are disabled
    regardless of ``HF_OFFLINE`` (see ``local_rag.runtime.model_download_guard``).
    """
    global _CONFIGURED
    if _CONFIGURED:
        return
    _CONFIGURED = True
    from local_rag.runtime.model_download_guard import enforce_model_download_policy

    enforce_model_download_policy()
    if not is_hf_offline():
        return
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
