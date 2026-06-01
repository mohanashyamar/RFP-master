"""Builder save pipeline: compile+apply, no auto-wipe, post-save hints."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from api.services.builder_save import (
    compute_post_save_hint,
    resolved_models_payload,
    save_library_settings,
)
from local_rag.compatibility.types import CompatibilityIssue, IndexFingerprint
from local_rag.design.loader import default_library_design
from local_rag.design.schema import LibraryDesign, PlatformDesign
from local_rag.project.loader import apply_project, save_manifest
from local_rag.project.manifest import ProjectManifest


def test_apply_project_does_not_wipe_index(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))
    root = tmp_path / "projects" / "demo"
    root.mkdir(parents=True)
    manifest = ProjectManifest(
        project_id="demo",
        embedding={"model": "BAAI/bge-small-en-v1.5", "provider": "local", "family": "bge"},
        chunking={"prose": {"chunk_tokens": 512, "overlap_tokens": 64}},
        index_fingerprint=IndexFingerprint(
            embedding_model="BAAI/bge-m3",
            embedding_provider="local",
            dimensions=1024,
            embedding_family="bge",
            chunk_tokens=512,
            overlap_tokens=64,
        ).to_dict(),
    )
    save_manifest(manifest)
    wiped: list[str] = []

    def _fake_wipe(**_kwargs: object) -> None:
        wiped.append("yes")

    monkeypatch.setattr("local_rag.index.wipe.wipe_vector_index", _fake_wipe)
    with patch("local_rag.project.loader.write_project_env"):
        with patch("local_rag.project.loader.save_manifest"):
            issues = apply_project(manifest, sync_process_runtime=False)
    assert not wiped
    assert any(i.code == "DIMENSION_MISMATCH" for i in issues)


def test_resolved_models_inherit_org_default() -> None:
    platform = PlatformDesign.from_dict(
        {
            "blocks": {
                "embedding_default": {"model_id": "BAAI/bge-m3", "source": "offline_catalog"},
                "rerank_default": {"model_id": "BAAI/bge-reranker-v2-m3", "source": "offline_catalog"},
            },
        }
    )
    design = LibraryDesign(project_id="lib1", overrides={"embedding": None, "rerank": None})
    active = resolved_models_payload(design, platform)
    assert active["embedding"]["model_id"] == "BAAI/bge-m3"
    assert active["embedding"]["inherited"] is True
    assert active["reranker"]["inherited"] is True


def test_compute_post_save_hint_reindex_required() -> None:
    issues = [
        CompatibilityIssue(
            code="DIMENSION_MISMATCH",
            severity="block",
            message="dim",
            remediation="reindex",
        ),
    ]
    hint = compute_post_save_hint(
        issues,
        embedding_model="a",
        rerank_model="b",
        warm_was_running=False,
        warm_refreshed=False,
    )
    assert hint == "reindex_required"


def test_save_library_settings_applies(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))
    proj_root = tmp_path / "projects" / "lib1"
    proj_root.mkdir(parents=True)
    design = default_library_design("lib1")
    design.overrides = {
        "embedding": {"model_id": "BAAI/bge-small-en-v1.5", "source": "offline_catalog"},
    }
    platform = PlatformDesign.from_dict(
        {
            "blocks": {
                "embedding_default": {"model_id": "BAAI/bge-m3", "source": "offline_catalog"},
                "rerank_default": {"model_id": "BAAI/bge-reranker-base", "source": "offline_catalog"},
                "vector_store": {"provider": "chroma", "path_template": "projects/lib1/vector_db"},
            },
        }
    )
    with patch("api.services.builder_save.load_platform_design", return_value=platform):
        with patch("api.services.builder_save.compile_library") as compile_mock:
            manifest = ProjectManifest(project_id="lib1", embedding={"model": "BAAI/bge-small-en-v1.5"})
            compile_mock.return_value = (manifest, [])
            with patch("api.services.builder_save.apply_project", return_value=[]):
                with patch("api.services.builder_save.refresh_warm_project", return_value=False):
                    res = save_library_settings("lib1", design)
    assert res["applied"] is True
    assert res["active"]["embedding"]["model_id"] == "BAAI/bge-small-en-v1.5"
    assert res["active"]["embedding"]["inherited"] is False
