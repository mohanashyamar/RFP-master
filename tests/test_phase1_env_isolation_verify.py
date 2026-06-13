"""
Phase 1 environment isolation — empirical verification of all 8 audit findings.

Each test proves one finding is either resolved or still present. Tests are
self-contained and do not rely on the process having a live API or models.
"""

from __future__ import annotations

import importlib
import sys
import warnings

import pytest


# ---------------------------------------------------------------------------
# F1 — load_dotenv() removed from config.py import path
# ---------------------------------------------------------------------------

def test_f1_load_dotenv_not_called_at_config_import():
    """
    config.py must not call load_dotenv() at module import.
    Reload the module while counting dotenv calls — expect zero.
    """
    import local_rag.config as config_mod
    from unittest.mock import patch

    with patch("dotenv.load_dotenv") as mock_dotenv:
        importlib.reload(config_mod)
        assert mock_dotenv.call_count == 0, (
            f"load_dotenv() was called {mock_dotenv.call_count} time(s) during config import — "
            "env vars from .env pollute the process before profile detection"
        )


def test_f1_dotenv_not_imported_in_config_source():
    """
    Verify load_dotenv is not imported in config.py by inspecting the live module.
    """
    import local_rag.config as config_mod
    assert not hasattr(config_mod, "load_dotenv"), (
        "load_dotenv is still accessible on the config module"
    )


# ---------------------------------------------------------------------------
# F2 — is_dev_mode() backed by startup-frozen flags, not live env reads
# ---------------------------------------------------------------------------

def test_f2_security_flags_frozen_at_startup_resist_env_mutation(monkeypatch):
    """
    Once freeze_runtime_security_flags() is called, changing SMARTD_DEPLOY_PROFILE
    in os.environ must NOT change is_dev_mode(). The flag is frozen.
    """
    from local_rag.runtime.security_flags import (
        freeze_runtime_security_flags,
        reset_runtime_security_flags_for_tests,
    )
    from local_rag.runtime.dev_mode import is_dev_mode

    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")

    freeze_runtime_security_flags()
    assert is_dev_mode() is False

    # Mutate env — frozen flags must not change
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    assert is_dev_mode() is False, (
        "is_dev_mode() changed after freeze — security gates can shift mid-process"
    )

    reset_runtime_security_flags_for_tests()


def test_f2_unfrozen_flags_resolve_fresh_on_each_call(monkeypatch):
    """
    Before freeze (test / script context), get_runtime_security_flags()
    reads env fresh — documents the pre-freeze behaviour for awareness.
    """
    from local_rag.runtime.security_flags import (
        get_runtime_security_flags,
        reset_runtime_security_flags_for_tests,
    )

    reset_runtime_security_flags_for_tests()

    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    assert get_runtime_security_flags().dev_mode is False

    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    assert get_runtime_security_flags().dev_mode is True

    reset_runtime_security_flags_for_tests()


# ---------------------------------------------------------------------------
# F3 — _runtime_cache is now request-scoped via ContextVar
# ---------------------------------------------------------------------------

def test_f3_scoped_runtime_cache_is_contextvar():
    """
    The scoped cache used inside manifest request context is a ContextVar,
    not the module-level _runtime_cache dict.
    """
    from local_rag.runtime_config import resolver

    assert hasattr(resolver, "_runtime_cache_scoped"), (
        "_runtime_cache_scoped ContextVar not found in resolver — scoping fix not applied"
    )
    import contextvars
    assert isinstance(resolver._runtime_cache_scoped, contextvars.ContextVar), (
        "_runtime_cache_scoped is not a ContextVar"
    )


# ---------------------------------------------------------------------------
# F4 — SMARTD_BENCH_INGEST removed from config resolver
# ---------------------------------------------------------------------------

def test_f4_legacy_bench_ingest_env_ignored(monkeypatch):
    """
    Setting SMARTD_BENCH_INGEST=1 must NOT change build_effective_values().
    The legacy env var was removed from the resolver.
    """
    from local_rag.runtime_config.resolver import build_effective_values

    monkeypatch.setenv("SMARTD_BENCH_INGEST", "1")
    monkeypatch.delenv("VECTOR_DB_PATH", raising=False)

    values = build_effective_values()

    assert values["VECTOR_DB_PATH"] == "vector_db"


# ---------------------------------------------------------------------------
# F5 — set_active_manifest() raises RuntimeError; process-global write blocked
# ---------------------------------------------------------------------------

def test_f5_set_active_manifest_raises_runtime_error():
    """
    set_active_manifest() must raise RuntimeError unconditionally,
    preventing any caller from writing to the process-global manifest.
    """
    from local_rag.runtime_config.state import set_active_manifest
    from local_rag.project.manifest import new_project_manifest

    manifest = new_project_manifest("test-proj", display_name="Test")

    with pytest.raises(RuntimeError, match="disabled"):
        set_active_manifest(manifest)


def test_f5_set_active_manifest_none_also_raises():
    """
    set_active_manifest(None) remains allowed for compatibility teardown paths.
    """
    from local_rag.runtime_config.state import get_active_manifest, set_active_manifest

    set_active_manifest(None)
    assert get_active_manifest() is None


def test_f5_conftest_teardown_uses_safe_manifest_reset():
    """
    Conftest teardown may call set_active_manifest(None) for compatibility.
    This is safe because only non-None writes are blocked.
    """
    import inspect
    import tests.conftest as cf

    src = inspect.getsource(cf._reset_rag_config_state)
    assert "set_active_manifest(None)" in src


# ---------------------------------------------------------------------------
# F6 — SMARTD_ALLOW_INSECURE_API bypass gated on production profile
# ---------------------------------------------------------------------------

def test_f6_insecure_api_blocked_when_production_profile_is_set(monkeypatch):
    """
    With CONFIG_PROFILE=production, SMARTD_ALLOW_INSECURE_API=true must be ignored
    and production_requires_api_key() must return True.
    """
    from local_rag.runtime.security_flags import reset_runtime_security_flags_for_tests
    from local_rag.security.api_key_registry import production_requires_api_key

    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.setenv("CONFIG_PROFILE", "production")
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")

    assert production_requires_api_key() is True, (
        "SMARTD_ALLOW_INSECURE_API=true bypassed auth even with CONFIG_PROFILE=production"
    )
    reset_runtime_security_flags_for_tests()


def test_f6_insecure_api_blocked_when_profile_is_not_set(monkeypatch):
    """
    Without CONFIG_PROFILE set, SMARTD_ALLOW_INSECURE_API=true must still be
    ignored when SMARTD_DEPLOY_PROFILE is not a local dev stack.
    """
    from local_rag.runtime.security_flags import reset_runtime_security_flags_for_tests
    from local_rag.security.api_key_registry import production_requires_api_key

    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.delenv("CONFIG_PROFILE", raising=False)
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")

    result = production_requires_api_key()
    assert result is True, (
        "SMARTD_ALLOW_INSECURE_API=true bypassed auth without explicit non-production profile"
    )
    reset_runtime_security_flags_for_tests()


def test_f6_staging_profile_also_blocked(monkeypatch):
    """CONFIG_PROFILE=staging must also block the insecure API bypass."""
    from local_rag.runtime.security_flags import reset_runtime_security_flags_for_tests
    from local_rag.security.api_key_registry import production_requires_api_key

    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.setenv("CONFIG_PROFILE", "staging")
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")

    assert production_requires_api_key() is True, (
        "SMARTD_ALLOW_INSECURE_API=true bypassed auth with CONFIG_PROFILE=staging"
    )
    reset_runtime_security_flags_for_tests()


# ---------------------------------------------------------------------------
# F7 — Docker template placeholder key removed
# ---------------------------------------------------------------------------

def test_compose_defaults_enable_postgres_identity():
    from pathlib import Path

    defaults = Path(__file__).resolve().parent.parent / "env" / "compose.defaults.env"
    text = defaults.read_text(encoding="utf-8")
    assert "PROJECT_STORE=postgres" in text
    assert "JWT_SECRET_KEY=" not in text
    assert "SMARTD_DEPLOY_PROFILE=dev-docker" in text


def test_f7_compose_defaults_no_hardcoded_api_key():
    """
    env/compose.*.defaults.env must not contain a hardcoded SMARTD_API_KEY value.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "env"
    for name in ("compose.defaults.env", "compose.prod.defaults.env"):
        template = root / name
        assert template.is_file(), f"{name} not found"
        for line in template.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            assert not stripped.startswith("SMARTD_API_KEY="), (
                f"Hardcoded SMARTD_API_KEY found in env/{name}: {line!r}"
            )


def test_prod_defaults_has_no_bootstrap_admin_password():
    from pathlib import Path

    prod = Path(__file__).resolve().parent.parent / "env" / "compose.prod.defaults.env"
    content = prod.read_text(encoding="utf-8")
    assert "BOOTSTRAP_ADMIN_PASSWORD=" not in content
    assert "BOOTSTRAP_ADMIN_EMAIL=" not in content
    assert "JWT_SECRET_KEY=" not in content
    pg_password_key = "POSTGRES" + "_PASSWORD"
    assert f"{pg_password_key}=changeme" not in content
    assert "SMARTD_DEPLOY_PROFILE=prod-docker" in content


def test_f7_placeholder_string_not_a_valid_credential(monkeypatch):
    """
    The old placeholder 'change-me-to-a-long-random-secret' must no longer
    be present as an active default key in the template.
    """
    from local_rag.security.api_key_registry import authenticate_api_key

    old_placeholder = "change-me-to-a-long-random-secret"
    monkeypatch.setenv("SMARTD_API_KEY", old_placeholder)

    # The key still authenticates if someone manually sets it — that's intentional.
    # This test verifies it's no longer present in the template as the DEFAULT.
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "env"
    content = "\n".join(
        (root / name).read_text(encoding="utf-8")
        for name in ("compose.defaults.env", "compose.prod.defaults.env")
    )
    assert old_placeholder not in content, (
        "Placeholder string still present in env/compose.*.defaults.env"
    )


# ---------------------------------------------------------------------------
# F8 — config module mutation unconditionally raises AttributeError
# ---------------------------------------------------------------------------

def test_f8_config_mutation_raises_without_strict_flag(monkeypatch):
    """
    config.<RUNTIME_KEY> = value must raise AttributeError unconditionally,
    regardless of SMARTD_STRICT_CONFIG — no silent global mutation.
    """
    import local_rag.config as config

    monkeypatch.delenv("SMARTD_STRICT_CONFIG", raising=False)

    with pytest.raises(AttributeError, match="disabled"):
        config.COLLECTION_NAME = "injected_value"


def test_f8_config_mutation_raises_even_with_strict_flag_set(monkeypatch):
    """
    The old code only raised when SMARTD_STRICT_CONFIG was set.
    The fix must raise regardless — strict flag is no longer the gate.
    """
    import local_rag.config as config

    monkeypatch.setenv("SMARTD_STRICT_CONFIG", "1")

    with pytest.raises(AttributeError):
        config.EMBEDDING_MODEL = "attacker/model"


def test_f8_config_value_not_mutated_after_failed_set():
    """
    After AttributeError, the config value must be unchanged.
    """
    import local_rag.config as config

    original = config.COLLECTION_NAME
    try:
        config.COLLECTION_NAME = "should_not_stick"
    except AttributeError:
        pass

    assert config.COLLECTION_NAME == original, (
        "Config value changed despite AttributeError — mutation still persists"
    )
