"""Pinned dependency alignment across pyproject.toml and Docker/requirements files."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_TRANSFORMERS_PIN = "4.53.0"
_CRYPTOGRAPHY_PIN = "46.0.7"
_INGEST_LIBS = ("pdfplumber", "tabulate", "openpyxl", "xlrd")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _pin_in_file(path: Path, package: str, version: str) -> None:
    text = _read(path)
    pattern = rf"{re.escape(package)}=={re.escape(version)}"
    assert re.search(pattern, text), f"{package}=={version} missing in {path}"


def test_cryptography_security_floor() -> None:
    _pin_in_file(ROOT / "requirements.txt", "cryptography", _CRYPTOGRAPHY_PIN)
    _pin_in_file(ROOT / "docker" / "api" / "requirements-cpu.txt", "cryptography", _CRYPTOGRAPHY_PIN)
    pyproject = _read(ROOT / "pyproject.toml")
    assert "cryptography>=46.0.7" in pyproject


def test_transformers_aligned_with_model_server() -> None:
    _pin_in_file(ROOT / "requirements.txt", "transformers", _TRANSFORMERS_PIN)
    _pin_in_file(
        ROOT / "docker" / "model-server" / "requirements-gpu.txt",
        "transformers",
        _TRANSFORMERS_PIN,
    )
    pyproject = _read(ROOT / "pyproject.toml")
    assert f"transformers=={_TRANSFORMERS_PIN}" in pyproject
    assert re.search(r'"transformers>=5', pyproject) is None


def test_gpu_lock_pins_transformers() -> None:
    lock = _read(ROOT / "docker" / "model-server" / "requirements-gpu.lock")
    assert f"transformers=={_TRANSFORMERS_PIN}" in lock


def test_pyproject_lists_ingest_tabular_dependencies() -> None:
    pyproject = _read(ROOT / "pyproject.toml")
    for lib in _INGEST_LIBS:
        assert f'"{lib}>=' in pyproject or f'"{lib}==' in pyproject, f"{lib} missing from pyproject.toml"


def test_requirements_txt_lists_ingest_tabular_dependencies() -> None:
    requirements = _read(ROOT / "requirements.txt")
    for lib in _INGEST_LIBS:
        assert re.search(rf"^{lib}==", requirements, re.MULTILINE), f"{lib} missing from requirements.txt"
