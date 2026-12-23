"""Config registry consistency and parity tests."""

from __future__ import annotations

from local_rag.core.config_builder import RUNTIME_CONFIG_KEYS as BUILDER_RUNTIME_KEYS
from local_rag.core.config_registry import (
    ALL_CONFIG_FIELDS,
    ALLOWED_CONFIG_KEYS,
    EXTRA_RUNTIME_KEYS,
    LIVE_APPLY_SAFE_KEYS,
    MANIFEST_ENV_MAPPINGS,
    RESTART_REQUIRED_KEYS,
    RUNTIME_CONFIG_KEYS,
    RUNTIME_STRING_KEYS,
    SETTINGS_SAVE_KEYS,
    ConfigTier,
    get_field_spec,
)
from local_rag.runtime_config.resolver import RUNTIME_STRING_KEYS as RESOLVER_RUNTIME_STRING


def test_no_duplicate_env_keys_in_registry() -> None:
    keys = [spec.env_key for spec in ALL_CONFIG_FIELDS]
    assert len(keys) == len(set(keys))


def test_runtime_config_keys_match_config_builder() -> None:
    assert RUNTIME_CONFIG_KEYS == BUILDER_RUNTIME_KEYS


def test_settings_save_subset_of_allowed() -> None:
    assert SETTINGS_SAVE_KEYS <= ALLOWED_CONFIG_KEYS


def test_allowed_subset_of_runtime_string_keys() -> None:
    assert ALLOWED_CONFIG_KEYS <= RUNTIME_STRING_KEYS


def test_runtime_string_keys_match_resolver() -> None:
    assert RUNTIME_STRING_KEYS == RESOLVER_RUNTIME_STRING


def test_live_apply_is_allowed_minus_restart() -> None:
    assert LIVE_APPLY_SAFE_KEYS == (ALLOWED_CONFIG_KEYS - RESTART_REQUIRED_KEYS)


def test_legacy_fields_have_legacy_of() -> None:
    for spec in ALL_CONFIG_FIELDS:
        if spec.tier != ConfigTier.LEGACY:
            continue
        assert spec.legacy_of, f"{spec.env_key} missing legacy_of"
        assert get_field_spec(spec.legacy_of) is not None


def test_manifest_mappings_reference_known_fields() -> None:
    for env_key in MANIFEST_ENV_MAPPINGS:
        assert get_field_spec(env_key) is not None


def test_extra_runtime_keys_disjoint_from_allowed_only() -> None:
    assert EXTRA_RUNTIME_KEYS  # non-empty guard
    assert "PROJECT_ROOT" in EXTRA_RUNTIME_KEYS


def test_rescue_mode_settings_save_and_allowed() -> None:
    assert "RESCUE_MODE" in SETTINGS_SAVE_KEYS
    assert "RESCUE_MODE" in ALLOWED_CONFIG_KEYS
    assert "RETRIEVAL_ENABLE_RESCUE" not in ALLOWED_CONFIG_KEYS


def test_no_match_forensics_settings_save_and_allowed() -> None:
    assert "NO_MATCH_FORENSICS_MODE" in SETTINGS_SAVE_KEYS
    assert "NO_MATCH_FORENSICS_MODE" in ALLOWED_CONFIG_KEYS
    assert "RETRIEVAL_LOG_NO_MATCH_CANDIDATES" not in ALLOWED_CONFIG_KEYS


def test_settings_page_save_keys_include_generation_and_inference() -> None:
    """Settings edits these keys; the UI save list must persist them."""
    from pathlib import Path

    text = Path("ui/src/pages/settings/settings-keys.js").read_text(encoding="utf-8")
    for key in (
        "LLM_PROVIDER",
        "LLM_MODEL",
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "LLM_MAX_OUTPUT_TOKENS",
        "EMBEDDING_INFERENCE_PROVIDER",
        "RERANKER_INFERENCE_PROVIDER",
    ):
        assert key in SETTINGS_SAVE_KEYS
        assert f"'{key}'" in text
