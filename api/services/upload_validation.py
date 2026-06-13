"""Upload filename and content validation helpers."""

from __future__ import annotations

from pathlib import Path

_MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF",),
    ".docx": (b"PK\x03\x04",),
    ".xlsx": (b"PK\x03\x04",),
    ".pptx": (b"PK\x03\x04",),
    ".zip": (b"PK\x03\x04",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".gif": (b"GIF87a", b"GIF89a"),
    ".webp": (b"RIFF",),
}


def reject_double_extension_filename(filename: str) -> str | None:
    """Return a reject reason when the basename contains nested extensions."""
    safe_name = Path(filename).name
    if not safe_name:
        return filename
    if "." in Path(safe_name).stem:
        return f"{filename} (double extension not allowed)"
    return None


def magic_byte_mismatch_reason(content: bytes, extension: str) -> str | None:
    """Return a reject reason when content magic bytes do not match the extension."""
    ext = (extension or "").lower()
    if not ext or ext not in _MAGIC_SIGNATURES:
        return None
    if not content:
        return f"empty file ({ext})"
    for prefix in _MAGIC_SIGNATURES[ext]:
        if ext == ".webp":
            if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
                return None
            continue
        if content.startswith(prefix):
            return None
    return f"content does not match extension {ext}"
