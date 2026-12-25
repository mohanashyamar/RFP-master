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


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _requirement_floor(path: Path, package: str) -> tuple[int, ...]:
    """Lowest version a requirement line allows (``pkg==X`` or ``pkg>=X``)."""
    match = re.search(
        rf"^{re.escape(package)}(?:\[[^\]]*\])?\s*(==|>=)\s*([0-9]+(?:\.[0-9]+)*)",
        _read(path),
        re.MULTILINE,
    )
    assert match, f"{package} requirement missing in {path}"
    return _version_tuple(match.group(2))


def test_cryptography_security_floor() -> None:
    floor = _version_tuple(_CRYPTOGRAPHY_PIN)
    _pin_in_file(ROOT / "requirements.txt", "cryptography", _CRYPTOGRAPHY_PIN)
    # The CPU image may pin (==) or floor (>=) cryptography, but never below the security floor.
    cpu_requirements = ROOT / "docker" / "api" / "requirements-cpu.txt"
    assert _requirement_floor(cpu_requirements, "cryptography") >= floor, (
        f"cryptography floor in {cpu_requirements} is below {_CRYPTOGRAPHY_PIN}"
    )
    pyproject = _read(ROOT / "pyproject.toml")
    assert f"cryptography>={_CRYPTOGRAPHY_PIN}" in pyproject
    lock = ROOT / "docker" / "api" / "requirements-cpu.lock"
    locked = re.search(r"^cryptography==([0-9]+(?:\.[0-9]+)*)", _read(lock), re.MULTILINE)
    assert locked, f"cryptography missing in {lock}"
    assert _version_tuple(locked.group(1)) >= floor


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
