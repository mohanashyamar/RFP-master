"""Compatibility catalog caches clear after model download."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.compatibility import catalog, stacks
from local_rag.models import downloader


def test_download_model_clears_compatibility_caches() -> None:
    catalog.load_catalog.cache_clear()
    stacks.load_search_stacks.cache_clear()
    catalog.load_catalog()
    stacks.load_search_stacks()
    with patch("huggingface_hub.snapshot_download"), patch(
        "local_rag.models.downloader.register_model",
    ), patch("local_rag.models.downloader._folder_sha256", return_value="abc"):
        downloader.download_model("org/model")
    info_catalog = catalog.load_catalog.cache_info()
    info_stacks = stacks.load_search_stacks.cache_info()
    assert info_catalog.currsize == 0 or info_catalog.misses > 0
    assert info_stacks.currsize == 0 or info_stacks.misses > 0
