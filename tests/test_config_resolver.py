"""Config layering resolver tests."""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from local_rag.config import reload_runtime_config
from local_rag.runtime_config.resolver import build_effective_values
from local_rag.project.manifest import new_project_manifest
from local_rag.settings_schema import ALLOWED_CONFIG_KEYS, BUILTIN_DEFAULTS


def test_build_effective_values_defaults():
    from local_rag.runtime_config.state import request_manifest_context

    with request_manifest_context(None):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("COLLECTION_NAME", None)
            values = build_effective_values()
    assert values["COLLECTION_NAME"] == BUILTIN_DEFAULTS["COLLECTION_NAME"]
    assert values["EMBEDDING_MODEL"] == BUILTIN_DEFAULTS["EMBEDDING_MODEL"]


_DEFAULT_INDEX = {
    "collection": "custom_kb",
    "path": "projects/test-kb/vector_db",
    "tenant": "default",
    "database": "default_db",
    "bm25_path": "projects/test-kb/bm25",
}


def test_manifest_overrides_env():
    from local_rag.runtime_config.state import request_manifest_context

    manifest = new_project_manifest("test-kb", display_name="Test")
    manifest.index["collection"] = "custom_kb"
    with patch(
        "local_rag.org.storage.resolve_vector_index_for_project",
        return_value=_DEFAULT_INDEX,
    ):
        with request_manifest_context(manifest):
            with patch.dict(os.environ, {"COLLECTION_NAME": "from_env"}, clear=False):
                values = build_effective_values()
            assert values["COLLECTION_NAME"] == "custom_kb"


def test_reload_updates_config_module():
    from local_rag import config
    from local_rag.core.config_builder import get_active_rag_config
    with patch.dict(os.environ, {"COLLECTION_NAME": "reload_test_col"}, clear=False):
        reload_runtime_config()
    assert config.COLLECTION_NAME == "reload_test_col"
    assert get_active_rag_config().storage.collection_name == "reload_test_col"


def test_runtime_keys_cover_allowed():
    from local_rag.runtime_config.resolver import RUNTIME_STRING_KEYS
    assert ALLOWED_CONFIG_KEYS <= RUNTIME_STRING_KEYS
