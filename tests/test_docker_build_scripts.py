"""Docker build script alignment — env files, redeploy flags, and image context."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_build_scripts_reference_versions_env() -> None:
  paths = [
      ROOT / "scripts" / "docker" / "build-all.ps1",
      ROOT / "scripts" / "docker" / "build-all.sh",
      ROOT / "scripts" / "docker" / "setup-from-zip.sh",
      ROOT / "scripts" / "docker" / "compose-stack-common.ps1",
  ]
  for path in paths:
      text = path.read_text(encoding="utf-8")
      assert "versions.env" in text, f"{path.name} must load versions.env"


def test_build_scripts_support_up_flag() -> None:
  ps1 = (ROOT / "scripts" / "docker" / "build-all.ps1").read_text(encoding="utf-8")
  sh = (ROOT / "scripts" / "docker" / "build-all.sh").read_text(encoding="utf-8")
  assert "[switch]$Up" in ps1 or "$Up" in ps1
  assert "Invoke-ComposeUp" in ps1
  assert "--up" in sh
  assert "force-recreate" in sh


def test_dockerignore_excludes_model_weights() -> None:
  text = (ROOT / ".dockerignore").read_text(encoding="utf-8")
  assert "models/embedding/" in text
  assert "models/reranking/" in text
  assert "models/.hf_cache/" in text
  assert "projects/" in text


def test_api_dockerfile_copies_prompt_paths() -> None:
  text = (ROOT / "docker" / "api" / "Dockerfile").read_text(encoding="utf-8")
  for fragment in ("COPY src", "COPY api", "COPY services", "COPY alembic"):
      assert fragment in text, f"Missing {fragment} in API Dockerfile"
