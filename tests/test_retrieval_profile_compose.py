"""P2-05 / P2-06: retrieval.profile → RETRIEVAL_PRESET and compose profiles."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from local_rag.core.config_registry.model_fields import (
    RETRIEVAL_PROFILE_TO_PRESET,
    retrieval_preset_for_profile,
)
from local_rag.project.loader import manifest_to_env_updates
from local_rag.project.manifest import ProjectManifest

ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_INDEX = {
    "collection": "demo_kb",
    "path": "projects/_workspace/orgs/default/vector_db",
    "tenant": "default",
    "database": "default_db",
    "bm25_path": "projects/_workspace/orgs/default/bm25/demo",
}


@pytest.fixture(autouse=True)
def _patch_index_resolution():
    with patch(
        "local_rag.org.storage.resolve_vector_index_for_project",
        return_value=_DEFAULT_INDEX,
    ):
        yield


def test_retrieval_profile_maps_to_retrieval_preset() -> None:
    assert retrieval_preset_for_profile("balanced") == "recommended"
    assert retrieval_preset_for_profile("precise") == "higher_accuracy"
    assert retrieval_preset_for_profile("quality") == "higher_accuracy"
    assert RETRIEVAL_PROFILE_TO_PRESET["fast"] == "recommended"


def test_manifest_emits_retrieval_preset_from_profile() -> None:
    manifest = ProjectManifest(
        project_id="demo",
        retrieval={"profile": "quality"},
    )
    updates = manifest_to_env_updates(manifest)
    assert updates["RETRIEVAL_PRESET"] == "higher_accuracy"
    assert updates["VECTOR_FETCH_PER_QUERY"] == "10"


def test_manifest_balanced_emits_recommended_preset() -> None:
    manifest = ProjectManifest(project_id="demo", retrieval={"profile": "balanced"})
    updates = manifest_to_env_updates(manifest)
    assert updates["RETRIEVAL_PRESET"] == "recommended"


def test_apply_project_warns_when_env_retrieval_preset_set(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("RETRIEVAL_PRESET", "higher_accuracy")
    from local_rag.project.loader import _warn_retrieval_preset_env_deprecated

    with patch("local_rag.project.loader.log.warning") as warn:
        _warn_retrieval_preset_env_deprecated("balanced")
    assert warn.called
    assert "RETRIEVAL_PRESET" in warn.call_args.args[0]
    assert "ignored" in warn.call_args.args[0]


def test_compose_chroma_service_has_profile() -> None:
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    chroma_section = text.split("  chroma:", 1)[1].split("\n  redis:", 1)[0]
    assert 'profiles: ["chroma"]' in chroma_section


def test_compose_postgres_starts_without_a_profile() -> None:
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    postgres_section = text.split("  postgres:", 1)[1].split("\n  chroma:", 1)[0]
    assert "pgvector/pgvector" in postgres_section
    assert "profiles:" not in postgres_section


def test_compose_yml_does_not_set_retrieval_preset() -> None:
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "RETRIEVAL_PRESET" not in text


def test_makefile_dev_and_prod_share_stack_profiles() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "PROFILES_STACK" in makefile
    assert "dev-pgvector:" in makefile
    dev_block = makefile.split("dev: preflight-for-up", 1)[1].split("\n\n", 1)[0]
    prod_block = makefile.split("prod: preflight-for-prod", 1)[1].split("\n\n", 1)[0]
    assert "PROFILES_STACK" in dev_block
    assert "PROFILES_STACK" in prod_block
    assert "--profile chroma" in makefile
    assert "--profile pgvector" in makefile


def test_env_example_documents_compose_profiles() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "COMPOSE_PROFILES=chroma,pgvector" in text
    assert "retrieval.profile" in text
