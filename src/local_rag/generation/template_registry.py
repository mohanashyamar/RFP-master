"""Prompt template catalog (built-in + workspace user templates)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from local_rag.runtime_config.paths import active_project_root

_BUILTIN_DIR = Path(__file__).resolve().parent / "templates"
_USER_DIR_NAME = "templates"
_REQUIRED_USER_PLACEHOLDERS = ("{{question}}",)
@dataclass
class PromptTemplate:
    id: str
    label: str
    domain: str
    answer_system: str
    user_template: str
    is_builtin: bool = False


def _user_templates_dir() -> Path:
    return active_project_root() / "projects" / "_workspace" / _USER_DIR_NAME


def _load_yaml_file(path: Path) -> PromptTemplate | None:
    if not path.is_file():
        return None
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return None
    template_id = str(raw.get("id", path.stem)).strip()
    if not template_id:
        return None
    return PromptTemplate(
        id=template_id,
        label=str(raw.get("label", template_id)).strip(),
        domain=str(raw.get("domain", "general")).strip(),
        answer_system=str(raw.get("answer_system", "")).strip(),
        user_template=str(raw.get("user_template", "{{context}}\n\nQuestion: {{question}}")).strip(),
        is_builtin=bool(raw.get("is_builtin", False)),
    )


def validate_prompt_template(template: PromptTemplate) -> list[str]:
    """Return human-readable validation errors (empty when valid)."""
    errors: list[str] = []
    if not template.id.strip():
        errors.append("Template id is required.")
    if not template.label.strip():
        errors.append("Template label is required.")
    user = template.user_template or ""
    for placeholder in _REQUIRED_USER_PLACEHOLDERS:
        if placeholder not in user:
            errors.append(f"user_template must include {placeholder}.")
    return errors


class TemplateRegistry:
    def __init__(self) -> None:
        self._list_cache: list[PromptTemplate] | None = None

    def _invalidate_cache(self) -> None:
        self._list_cache = None

    def list(self) -> list[PromptTemplate]:
        if self._list_cache is not None:
            return list(self._list_cache)
        seen: dict[str, PromptTemplate] = {}
        for path in sorted(_BUILTIN_DIR.glob("*.yaml")):
            item = _load_yaml_file(path)
            if item is not None:
                seen[item.id] = item
        user_dir = _user_templates_dir()
        if user_dir.is_dir():
            for path in sorted(user_dir.glob("*.yaml")):
                item = _load_yaml_file(path)
                if item is not None:
                    item = PromptTemplate(
                        id=item.id,
                        label=item.label,
                        domain=item.domain,
                        answer_system=item.answer_system,
                        user_template=item.user_template,
                        is_builtin=False,
                    )
                    seen[item.id] = item
        items = sorted(seen.values(), key=lambda t: (not t.is_builtin, t.label.lower()))
        self._list_cache = items
        return list(items)

    def get(self, template_id: str) -> PromptTemplate | None:
        for item in self.list():
            if item.id == template_id.strip():
                return item
        return None

    def save(self, template: PromptTemplate) -> Path:
        if template.is_builtin:
            raise ValueError("Built-in templates cannot be saved via the registry.")
        validation_errors = validate_prompt_template(template)
        if validation_errors:
            raise ValueError("; ".join(validation_errors))
        directory = _user_templates_dir()
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{template.id}.yaml"
        payload = {
            "id": template.id,
            "label": template.label,
            "domain": template.domain,
            "answer_system": template.answer_system,
            "user_template": template.user_template,
            "is_builtin": False,
        }
        path.write_text(yaml.dump(payload, sort_keys=False), encoding="utf-8")
        self._invalidate_cache()
        return path

    def delete(self, template_id: str) -> bool:
        path = _user_templates_dir() / f"{template_id}.yaml"
        if not path.is_file():
            return False
        path.unlink()
        self._invalidate_cache()
        return True


_default_registry: TemplateRegistry | None = None


def get_template_registry() -> TemplateRegistry:
    global _default_registry
    if _default_registry is None:
        _default_registry = TemplateRegistry()
    return _default_registry


def _generation_prompts_dict(generation: dict) -> dict:
    prompts = generation.get("prompts") or {}
    return prompts if isinstance(prompts, dict) else {}


def _merge_registry_template(
    registry: TemplateRegistry,
    template_id: str,
    answer: str,
    user: str,
    default_user: str,
) -> tuple[str, str]:
    if not template_id:
        return answer, user
    found = registry.get(template_id)
    if found is None:
        return answer, user
    if not answer:
        answer = found.answer_system
    if user == default_user and found.user_template:
        user = found.user_template
    return answer, user


def _default_answer_system(registry: TemplateRegistry) -> str:
    general = registry.get("general-qa")
    if general is None:
        raise RuntimeError(
            "Required template 'general-qa' not found in templates directory. "
            "Ensure templates/general-qa.yaml is present."
        )
    return general.answer_system


def resolve_generation_prompts(
    generation: dict,
) -> tuple[str, str]:
    """Return (answer_system, user_template) from manifest generation block."""
    from local_rag.generation.config import DEFAULT_USER_TEMPLATE

    registry = get_template_registry()
    prompts = _generation_prompts_dict(generation)
    template_id = str(generation.get("template_id", "") or "").strip()
    answer = str(prompts.get("answer_system", "") or "").strip()
    user = str(prompts.get("user_template", "") or "").strip() or DEFAULT_USER_TEMPLATE
    answer, user = _merge_registry_template(
        registry, template_id, answer, user, DEFAULT_USER_TEMPLATE,
    )
    if not answer:
        answer = _default_answer_system(registry)
    return answer, user
