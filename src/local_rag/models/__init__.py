"""Local model folder management."""

from local_rag.models.downloader import download_model
from local_rag.models.local_registry import LocalModelRecord, is_installed, list_installed, register_model
from local_rag.models.paths import local_models_root, resolve_model_reference

__all__ = [
    "LocalModelRecord",
    "download_model",
    "is_installed",
    "list_installed",
    "local_models_root",
    "register_model",
    "resolve_model_reference",
]
