"""export_to_app substitutes __APP_NAME__ in all scaffolded text files."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from local_rag.project.loader import export_to_app
from local_rag.project.manifest import ProjectManifest


@pytest.fixture
def export_root(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    templates = root / "templates" / "app"
    templates.mkdir(parents=True)
    (templates / "config.py").write_text(
        'APP_ID = "__APP_NAME__"\nCOLLECTION_NAME = f"{APP_ID}_kb"\n',
        encoding="utf-8",
    )
    (templates / "mcp_server.py").write_text(
        'APP_ID = "__APP_NAME__"\nmcp = create_mcp_server(APP_ID)\n',
        encoding="utf-8",
    )
    (templates / ".env.example").write_text("APP=__APP_NAME__\n", encoding="utf-8")
    prompts = templates / "prompts"
    prompts.mkdir()
    (prompts / "instructions.md").write_text("# __APP_NAME__ knowledge base\n", encoding="utf-8")
    projects = root / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.active_project_root", lambda: root)
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)

    def _write_env(manifest: ProjectManifest) -> Path:
        env_path = projects / manifest.project_id / ".env"
        env_path.parent.mkdir(parents=True, exist_ok=True)
        env_path.write_text("KEY=1\n", encoding="utf-8")
        return env_path

    monkeypatch.setattr("local_rag.project.loader.apply_project", lambda *a, **k: [])
    monkeypatch.setattr("local_rag.project.loader.write_project_env", _write_env)
    monkeypatch.setattr("local_rag.project.loader.save_manifest", lambda m: None)
    return root


def test_export_to_app_substitutes_app_name_in_python_and_markdown(export_root) -> None:
    manifest = ProjectManifest(project_id="my-app", display_name="My App")
    with patch("local_rag.project.loader.validate_project", return_value=[]):
        dest = export_to_app(manifest, app_name="my-app")
    assert dest == export_root / "apps" / "my_app"
    assert (dest / "config.py").read_text(encoding="utf-8") == (
        'APP_ID = "my_app"\nCOLLECTION_NAME = f"{APP_ID}_kb"\n'
    )
    assert (dest / "mcp_server.py").read_text(encoding="utf-8") == (
        'APP_ID = "my_app"\nmcp = create_mcp_server(APP_ID)\n'
    )
    assert (dest / ".env.example").read_text(encoding="utf-8") == "APP=my_app\n"
    assert (dest / "prompts" / "instructions.md").read_text(encoding="utf-8") == (
        "# my_app knowledge base\n"
    )
    for path in dest.rglob("*"):
        if path.is_file():
            assert "__APP_NAME__" not in path.read_text(encoding="utf-8")
