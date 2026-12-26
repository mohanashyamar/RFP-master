"""Prompt template loading and variable substitution."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Any

_PROJECT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")

from local_rag import config

_VAR_RE = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def render_template(template: str, variables: dict[str, str]) -> str:
    def repl(match: re.Match[str]) -> str:
        key = match.group(1)
        return variables.get(key, match.group(0))

    return _VAR_RE.sub(repl, template)


def build_user_message(
    *,
    user_template: str,
    question: str,
    context: str,
) -> str:
    return render_template(
        user_template,
        {
            "question": question,
            "context": context,
            "retrieved_context": context,
        },
    )


def _safe_project_id(project_id: str) -> str:
    raw = (project_id or "").strip()
    safe = PurePosixPath(raw).name
    if not safe or safe != raw or not _PROJECT_ID_RE.fullmatch(safe):
        raise ValueError(f"Invalid project_id: {project_id!r}")
    return safe


def project_prompts_dir(project_id: str) -> Path:
    from local_rag.runtime_config.paths import active_project_root

    return active_project_root() / "projects" / _safe_project_id(project_id) / "prompts"


def _safe_prompt_filename(filename: str) -> str:
    raw = (filename or "").strip()
    if (
        not raw
        or "\x00" in raw
        or "/" in raw
        or "\\" in raw
        or raw in {".", ".."}
        or ".." in raw
        or PurePosixPath(raw).name != raw
    ):
        raise ValueError(f"Invalid prompt filename: {filename!r}")
    return raw


def _resolve_prompt_path(directory: Path, filename: str) -> Path:
    safe_name = _safe_prompt_filename(filename)
    base = directory.resolve()
    target = (directory / safe_name).resolve()
    if not target.is_relative_to(base):
        raise ValueError(f"Prompt path escapes prompts directory: {filename!r}")
    return target


def load_prompt_file(project_id: str, filename: str) -> str | None:
    directory = project_prompts_dir(project_id)
    path = _resolve_prompt_path(directory, filename)
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8").strip()


def save_prompt_file(project_id: str, filename: str, content: str) -> Path:
    directory = project_prompts_dir(project_id)
    directory.mkdir(parents=True, exist_ok=True)
    path = _resolve_prompt_path(directory, filename)
    path.write_text(content, encoding="utf-8")
    return path


def merge_prompts_from_files(
    project_id: str,
    generation: dict[str, Any],
) -> dict[str, Any]:
    """Overlay file-based prompts when manifest references them."""
    out = dict(generation)
    prompts = dict(out.get("prompts") or {})
    if prompts.get("answer_system_file"):
        text = load_prompt_file(project_id, str(prompts["answer_system_file"]))
        if text:
            prompts["answer_system"] = text
    if prompts.get("user_template_file"):
        text = load_prompt_file(project_id, str(prompts["user_template_file"]))
        if text:
            prompts["user_template"] = text
    out["prompts"] = prompts
    return out
