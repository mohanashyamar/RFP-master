"""Per-organization platform.design paths."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.design.loader import load_platform_design, platform_design_path, save_platform_design
from local_rag.design.schema import default_platform_design


@pytest.fixture
def design_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    (projects / "_workspace").mkdir(parents=True)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    yield


def test_platform_design_per_org(design_env) -> None:
  design_a = default_platform_design("Org A")
  design_b = default_platform_design("Org B")
  save_platform_design(design_a, org_id="org-a")
  save_platform_design(design_b, org_id="org-b")
  assert platform_design_path("org-a") != platform_design_path("org-b")
  loaded_a = load_platform_design(org_id="org-a")
  loaded_b = load_platform_design(org_id="org-b")
  assert loaded_a.to_dict()
  assert loaded_b.to_dict()
  assert platform_design_path("org-a").is_file()
  assert platform_design_path("org-b").is_file()
