"""Runtime config validation tests."""

from __future__ import annotations

import os
from unittest.mock import patch

from local_rag.project.manifest import new_project_manifest
from local_rag.runtime_config.validate import (
    env_manifest_drift_warnings,
    validate_runtime_config,
    validate_settings_save_subset,
)


def test_validate_settings_save_subset_empty() -> None:
    assert validate_settings_save_subset() == []


def test_env_manifest_drift_when_env_differs_from_manifest() -> None:
    warnings = env_manifest_drift_warnings(
        {"EMBEDDING_MODEL": "from-env"},
        {"EMBEDDING_MODEL": "from-manifest"},
    )
    assert len(warnings) == 1
    assert "EMBEDDING_MODEL" in warnings[0]


_DEFAULT_INDEX = {
    "collection": "validate_kb",
    "path": "projects/validate-kb/vector_db",
    "tenant": "default",
    "database": "default_db",
    "bm25_path": "projects/validate-kb/bm25",
}


def test_validate_runtime_config_with_active_manifest() -> None:
    from local_rag.runtime_config.state import request_manifest_context

    manifest = new_project_manifest("validate-kb", display_name="Validate")
    manifest.embedding["model"] = "manifest-embed"
    with patch(
        "local_rag.org.storage.resolve_vector_index_for_project",
        return_value=_DEFAULT_INDEX,
    ):
        with request_manifest_context(manifest):
            with patch.dict(os.environ, {"EMBEDDING_MODEL": "env-embed"}, clear=False):
                summary = validate_runtime_config(log_summary=False)
            assert summary["manifest_key_count"] > 0
            assert summary["invalid_settings_save_keys"] == []
            assert any("EMBEDDING_MODEL" in w for w in summary["env_manifest_drift_warnings"])
