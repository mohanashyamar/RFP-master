"""Regression: platform code must not reintroduce legacy RFP product identifiers."""

from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_PLATFORM_DIRS = (
    _ROOT / "api",
    _ROOT / "services",
    _ROOT / "src" / "local_rag",
)
_FORBIDDEN = (
    "lib-rfp",
    "RFP Knowledge Base",
    "rfp-bm25",
)


def _iter_platform_py_files() -> list[Path]:
    files: list[Path] = []
    for base in _PLATFORM_DIRS:
        if not base.is_dir():
            continue
        for path in base.rglob("*.py"):
            if "apps" in path.parts and "examples" in path.parts:
                continue
            files.append(path)
    return files


def test_platform_code_has_no_legacy_rfp_product_identifiers() -> None:
    violations: list[str] = []
    for path in _iter_platform_py_files():
        text = path.read_text(encoding="utf-8")
        for needle in _FORBIDDEN:
            if needle in text:
                violations.append(f"{path.relative_to(_ROOT)}: {needle!r}")
    assert not violations, "Legacy RFP product identifiers found:\n" + "\n".join(violations)
