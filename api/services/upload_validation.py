"""Upload filename, content, and archive safety validation helpers."""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

_MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF",),
    ".docx": (b"PK\x03\x04",),
    ".xlsx": (b"PK\x03\x04",),
    ".xlsm": (b"PK\x03\x04",),
    ".pptx": (b"PK\x03\x04",),
    ".ods": (b"PK\x03\x04",),
    ".zip": (b"PK\x03\x04",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".gif": (b"GIF87a", b"GIF89a"),
    ".webp": (b"RIFF",),
}

_ZIP_BACKED_EXTENSIONS = frozenset({".zip", ".docx", ".xlsx", ".xlsm", ".pptx", ".ods"})
_DEFAULT_MAX_ARCHIVE_ENTRIES = 10_000
_DEFAULT_MAX_ARCHIVE_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
_DEFAULT_MAX_ARCHIVE_RATIO = 100.0
_RATIO_CHECK_MIN_BYTES = 10 * 1024 * 1024


def has_control_or_null_chars(name: str) -> bool:
    """Return True if filename contains null bytes or ASCII control characters."""
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in name)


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


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


def validate_archive_safety(path: Path, *, extension: str | None = None) -> str | None:
    """Validate ZIP/OOXML archives against corruption, zip-slip, and zip bombs.

    Returns a human-readable rejection reason, or None when safe/not an archive.
    """
    ext = (extension if extension is not None else path.suffix).lower()
    if ext not in _ZIP_BACKED_EXTENSIONS:
        return None
    max_entries = _int_env("INGEST_MAX_ARCHIVE_ENTRIES", _DEFAULT_MAX_ARCHIVE_ENTRIES)
    max_uncompressed = _int_env(
        "INGEST_MAX_ARCHIVE_UNCOMPRESSED_BYTES",
        _DEFAULT_MAX_ARCHIVE_UNCOMPRESSED_BYTES,
    )
    try:
        with zipfile.ZipFile(path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > max_entries:
                return f"archive exceeds maximum entry count ({len(infos)} > {max_entries})"
            total_uncompressed = 0
            total_compressed = 0
            for info in infos:
                member = info.filename
                if member.startswith("/") or member.startswith("\\") or ".." in Path(member).parts:
                    return f"archive contains unsafe path entry: {member!r}"
                total_uncompressed += max(0, int(info.file_size))
                total_compressed += max(0, int(info.compress_size))
                if total_uncompressed > max_uncompressed:
                    return (
                        f"archive uncompressed size exceeds limit "
                        f"({total_uncompressed} > {max_uncompressed} bytes)"
                    )
            if total_uncompressed >= _RATIO_CHECK_MIN_BYTES:
                denom = max(1, total_compressed)
                if (total_uncompressed / denom) > _DEFAULT_MAX_ARCHIVE_RATIO:
                    return "archive compression ratio exceeds safety limit (possible zip bomb)"
    except zipfile.BadZipFile:
        return f"corrupted or invalid {ext} archive"
    except OSError as exc:
        return f"failed to inspect archive: {exc}"
    return None
