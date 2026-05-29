"""Registry of models installed under ``models/local/``."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from local_rag.models.paths import (
    local_models_registry_root,
    local_models_root,
    model_local_dir,
    safe_model_dir_name,
)
from local_rag.security.paths import replace_file_under_root, write_text_under_root

REGISTRY_FILENAME = "registry.json"
REGISTRY_TMP_FILENAME = "registry.json.tmp"


@dataclass
class LocalModelRecord:
    model_id: str
    path: Path
    sha256: str | None = None


def _registry_path() -> Path:
    return local_models_registry_root() / REGISTRY_FILENAME


def _load_registry_data() -> dict[str, str]:
    reg_path = _registry_path()
    if not reg_path.is_file():
        legacy = local_models_root() / REGISTRY_FILENAME
        if legacy.is_file() and legacy != reg_path:
            try:
                raw = json.loads(legacy.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and raw:
                    return raw
            except json.JSONDecodeError:
                pass
        return {}
    try:
        raw = json.loads(reg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return raw if isinstance(raw, dict) else {}


def _save_registry_atomic(data: dict[str, str]) -> None:
    root = local_models_registry_root()
    root.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2)
    try:
        write_text_under_root(root, REGISTRY_TMP_FILENAME, payload)
        replace_file_under_root(root, REGISTRY_TMP_FILENAME, REGISTRY_FILENAME)
    except OSError as exc:
        from local_rag.logger import log

        log.warning(
            "Could not persist model registry under %s (%s). Continuing without registry update.",
            root,
            exc,
        )


def _models_tree_writable() -> bool:
    root = local_models_root()
    if not root.is_dir():
        return True
    probe = root / ".write_probe"
    try:
        probe.touch()
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def list_installed() -> list[LocalModelRecord]:
    root = local_models_root()
    if not root.is_dir():
        return []
    registry_raw: dict[str, str] = {}
    reg_path = _registry_path()
    if reg_path.is_file():
        try:
            registry_raw = json.loads(reg_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            registry_raw = {}
    records: list[LocalModelRecord] = []
    for entry in sorted(root.iterdir()):
        if not entry.is_dir() or entry.name == REGISTRY_FILENAME:
            continue
        model_id = next(
            (mid for mid, folder in registry_raw.items() if folder == entry.name),
            entry.name,
        )
        checksum_path = entry / "SHA256SUMS"
        sha = checksum_path.read_text(encoding="utf-8").strip() if checksum_path.is_file() else None
        records.append(LocalModelRecord(model_id=model_id, path=entry, sha256=sha))
    return records


def register_model(model_id: str, install_dir: Path, *, sha256: str | None = None) -> LocalModelRecord:
    root = local_models_root()
    root.mkdir(parents=True, exist_ok=True)
    target = model_local_dir(model_id)
    record_path = target
    if install_dir.resolve() != target.resolve():
        if target.exists():
            import shutil
            shutil.rmtree(target)
        import shutil
        shutil.copytree(install_dir, target)
    if sha256:
        (target / "SHA256SUMS").write_text(sha256, encoding="utf-8")
    data = _load_registry_data()
    data[model_id] = safe_model_dir_name(model_id)
    _save_registry_atomic(data)
    return LocalModelRecord(model_id=model_id, path=record_path, sha256=sha256)


def is_installed(model_id: str) -> bool:
    return model_local_dir(model_id).is_dir()


def assert_model_integrity(model_id: str) -> None:
    """Raise ``ModelIntegrityError`` when on-disk content does not match the registry digest."""
    from local_rag.models.downloader import _folder_sha256
    from local_rag.models.errors import ModelIntegrityError

    if not is_installed(model_id):
        return
    if not _models_tree_writable():
        return
    target = model_local_dir(model_id)
    registry_raw = _load_registry_data()
    folder_name = registry_raw.get(model_id)
    expected = None
    checksum_path = target / "SHA256SUMS"
    if checksum_path.is_file():
        expected = checksum_path.read_text(encoding="utf-8").strip()
    for record in list_installed():
        if record.model_id == model_id and record.sha256:
            expected = record.sha256
            break
    if not expected:
        return
    actual = _folder_sha256(target)
    if actual != expected:
        import shutil

        shutil.rmtree(target, ignore_errors=True)
        if folder_name and folder_name in registry_raw.values():
            data = dict(registry_raw)
            data.pop(model_id, None)
            _save_registry_atomic(data)
        raise ModelIntegrityError(
            f"Model {model_id!r} failed integrity check; removed corrupted install.",
        )


def uninstall_model(model_id: str) -> bool:
    """Remove a model directory and registry entry. Returns True when removed."""
    import shutil

    target = model_local_dir(model_id)
    if not target.is_dir():
        data = _load_registry_data()
        if model_id not in data:
            return False
        data.pop(model_id, None)
        _save_registry_atomic(data)
        return True
    shutil.rmtree(target, ignore_errors=True)
    data = _load_registry_data()
    data.pop(model_id, None)
    _save_registry_atomic(data)
    from local_rag.compatibility.stacks import clear_compatibility_caches

    clear_compatibility_caches()
    return True
