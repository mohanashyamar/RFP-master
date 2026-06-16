"""Prompt template catalog (built-in + org-scoped user templates)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from local_rag.runtime_config.paths import active_project_root

_BUILTIN_DIR = Path(__file__).resolve().parent / "templates"
_LEGACY_USER_DIR_NAME = "templates"
_ORG_TEMPLATE_DIR = "prompt-templates"
_REQUIRED_USER_PLACEHOLDERS = ("{{question}}",)
_YAML_GLOB = "*.yaml"


@dataclass
class PromptTemplate:
    id: str
    label: str
    domain: str
    answer_system: str
    user_template: str
    mcp_instructions: str = ""
    org_id: str | None = None
    is_builtin: bool = False


def _legacy_user_templates_dir() -> Path:
    return active_project_root() / "projects" / "_workspace" / _LEGACY_USER_DIR_NAME


def _org_templates_dir(org_id: str) -> Path:
    safe = (org_id or "").strip().replace("..", "").replace("/", "").replace("\\", "")
    return active_project_root() / "projects" / "_workspace" / "orgs" / safe / _ORG_TEMPLATE_DIR


def _load_yaml_file(path: Path, *, org_id: str | None = None) -> PromptTemplate | None:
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
        mcp_instructions=str(raw.get("mcp_instructions", "") or "").strip(),
        org_id=org_id or (str(raw.get("org_id", "") or "").strip() or None),
        is_builtin=bool(raw.get("is_builtin", False)),
    )


def _load_templates_from_dir(
    directory: Path,
    *,
    org_id: str | None = None,
) -> dict[str, PromptTemplate]:
    seen: dict[str, PromptTemplate] = {}
    if not directory.is_dir():
        return seen
    for path in sorted(directory.glob(_YAML_GLOB)):
        item = _load_yaml_file(path, org_id=org_id)
        if item is not None:
            seen[item.id] = item
    return seen


def _legacy_template_visible_for_org(item: PromptTemplate, oid: str) -> bool:
    if oid and item.org_id and item.org_id != oid:
        return False
    if oid and not item.org_id:
        return False
    return True


def _load_legacy_templates_for_org(oid: str) -> dict[str, PromptTemplate]:
    seen: dict[str, PromptTemplate] = {}
    legacy_dir = _legacy_user_templates_dir()
    if not legacy_dir.is_dir():
        return seen
    for path in sorted(legacy_dir.glob(_YAML_GLOB)):
        item = _load_yaml_file(path)
        if item is None:
            continue
        legacy_item = PromptTemplate(
            id=item.id,
            label=item.label,
            domain=item.domain,
            answer_system=item.answer_system,
            user_template=item.user_template,
            mcp_instructions=item.mcp_instructions,
            org_id=item.org_id,
            is_builtin=False,
        )
        if not _legacy_template_visible_for_org(legacy_item, oid):
            continue
        seen[legacy_item.id] = legacy_item
    return seen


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
        self._list_cache: dict[str | None, list[PromptTemplate]] = {}

    def _invalidate_cache(self, org_id: str | None = None) -> None:
        if org_id is None:
            self._list_cache.clear()
            return
        self._list_cache.pop(org_id, None)
        self._list_cache.pop(None, None)

    def _load_org_templates(self, org_id: str | None) -> dict[str, PromptTemplate]:
        oid = (org_id or "").strip()
        seen: dict[str, PromptTemplate] = {}
        if oid:
            seen.update(_load_templates_from_dir(_org_templates_dir(oid), org_id=oid))
        seen.update(_load_legacy_templates_for_org(oid))
        return seen

    def list(self, org_id: str | None = None) -> list[PromptTemplate]:
        cache_key = (org_id or "").strip() or None
        if cache_key in self._list_cache:
            return list(self._list_cache[cache_key])
        seen: dict[str, PromptTemplate] = {}
        for path in sorted(_BUILTIN_DIR.glob(_YAML_GLOB)):
            item = _load_yaml_file(path)
            if item is not None:
                seen[item.id] = item
        seen.update(self._load_org_templates(org_id))
        items = sorted(seen.values(), key=lambda t: (not t.is_builtin, t.label.lower()))
        self._list_cache[cache_key] = items
        return list(items)

    def get(self, template_id: str, org_id: str | None = None) -> PromptTemplate | None:
        for item in self.list(org_id):
            if item.id == template_id.strip():
                return item
        return None

    def get_for_org(self, template_id: str, org_id: str | None) -> PromptTemplate | None:
        return self.get(template_id, org_id)

    def save(self, template: PromptTemplate) -> Path:
        if template.is_builtin:
            raise ValueError("Built-in templates cannot be saved via the registry.")
        validation_errors = validate_prompt_template(template)
        if validation_errors:
            raise ValueError("; ".join(validation_errors))
        oid = (template.org_id or "").strip()
        if not oid:
            raise ValueError("org_id is required for org-scoped templates.")
        directory = _org_templates_dir(oid)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{template.id}.yaml"
        payload = {
            "id": template.id,
            "label": template.label,
            "domain": template.domain,
            "answer_system": template.answer_system,
            "user_template": template.user_template,
            "mcp_instructions": template.mcp_instructions,
            "org_id": oid,
            "is_builtin": False,
        }
        path.write_text(yaml.dump(payload, sort_keys=False), encoding="utf-8")
        self._invalidate_cache(oid)
        return path

    def delete(self, template_id: str, *, org_id: str | None = None) -> bool:
        oid = (org_id or "").strip()
        if oid:
            path = _org_templates_dir(oid) / f"{template_id}.yaml"
            if path.is_file():
                path.unlink()
                self._invalidate_cache(oid)
                return True
        legacy = _legacy_user_templates_dir() / f"{template_id}.yaml"
        if legacy.is_file():
            legacy.unlink()
            self._invalidate_cache(org_id)
            return True
        return False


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
    org_id: str | None = None,
) -> tuple[str, str]:
    if not template_id:
        return answer, user
    found = registry.get(template_id, org_id)
    if found is None:
        return answer, user
    if not answer:
        answer = found.answer_system
    if user == default_user and found.user_template:
        user = found.user_template
    return answer, user


def _default_answer_system() -> str:
    from local_rag.prompt.defaults import platform_default_answer_system

    return platform_default_answer_system()


def resolve_generation_prompts(
    generation: dict,
    *,
    org_id: str | None = None,
) -> tuple[str, str]:
    """Return (answer_system, user_template) from manifest generation block."""
    from local_rag.prompt.defaults import DEFAULT_USER_TEMPLATE

    registry = get_template_registry()
    prompts = _generation_prompts_dict(generation)
    template_id = str(generation.get("template_id", "") or "").strip()
    answer = str(prompts.get("answer_system", "") or "").strip()
    user = str(prompts.get("user_template", "") or "").strip() or DEFAULT_USER_TEMPLATE
    answer, user = _merge_registry_template(
        registry, template_id, answer, user, DEFAULT_USER_TEMPLATE, org_id,
    )
    if not answer:
        answer = _default_answer_system()
    return answer, user
