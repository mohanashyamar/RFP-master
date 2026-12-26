"""Upload filename, content, and archive safety validation helpers."""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF",),
    ".docx": (b"PK\x03\x04",),
    ".xlsx": (b"PK\x03\x04",),
    ".xlsm": (b"PK\x03\x04",),
    ".xlsb": (b"PK\x03\x04",),
    ".pptx": (b"PK\x03\x04",),
    ".ods": (b"PK\x03\x04",),
    ".doc": (_OLE2_MAGIC,),
    ".xls": (_OLE2_MAGIC,),
    ".ppt": (_OLE2_MAGIC,),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".gif": (b"GIF87a", b"GIF89a"),
    ".webp": (b"RIFF",),
}

_ZIP_BACKED_EXTENSIONS = frozenset({".zip", ".docx", ".xlsx", ".xlsm", ".xlsb", ".pptx", ".ods"})
_TEXT_EXTENSIONS = frozenset({".txt", ".md", ".csv", ".tsv", ".html", ".htm", ".xml", ".json"})
_DANGEROUS_NESTED_EXTENSIONS = frozenset({
    "exe", "bat", "cmd", "com", "msi", "scr", "pif", "vbs", "vbe",
    "js", "jse", "wsf", "wsh", "ps1", "sh", "bash", "zsh", "dll",
    "so", "dylib", "jar", "hta", "cpl", "reg", "php", "phtml",
    "asp", "aspx", "jsp", "py", "rb", "pl", "cgi", "elf", "bin",
    "app", "dmg", "pkg", "deb", "rpm",
})
_DEFAULT_MAX_ARCHIVE_ENTRIES = 10_000
_DEFAULT_MAX_ARCHIVE_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
_DEFAULT_MAX_ARCHIVE_RATIO = 100.0
_RATIO_CHECK_MIN_BYTES = 10 * 1024 * 1024
_ARCHIVE_READ_CHUNK_BYTES = 65536


def has_control_or_null_chars(name: str) -> bool:
    """Return True if filename contains null bytes or ASCII control characters."""
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in name)


def reject_double_extension_filename(filename: str) -> str | None:
    """Reject filenames hiding dangerous executable/script extensions before the final suffix."""
    safe_name = Path(filename).name
    if not safe_name:
        return filename
    stem = Path(safe_name).stem
    if "." not in stem:
        return None
    parts = [part.lower() for part in stem.split(".")[1:] if part]
    if any(part in _DANGEROUS_NESTED_EXTENSIONS for part in parts):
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


def text_binary_payload_reason(path: Path, *, extension: str | None = None) -> str | None:
    """Reject binary payloads disguised as plain-text formats (null bytes in sample)."""
    ext = (extension if extension is not None else path.suffix).lower()
    if ext not in _TEXT_EXTENSIONS:
        return None
    try:
        with path.open("rb") as fh:
            sample = fh.read(8192)
    except OSError as exc:
        return f"failed to inspect text file: {exc}"
    if b"\x00" in sample:
        if _is_valid_utf16_text(sample):
            return None
        return f"binary payload disguised as text ({ext})"
    return None


def _is_valid_utf16_text(sample: bytes) -> bool:
    """Allow genuine UTF-16 LE/BE text files (which naturally contain NUL high bytes)."""
    if len(sample) < 2:
        return False
    has_bom = sample.startswith((b"\xff\xfe", b"\xfe\xff"))
    if not has_bom:
        return False
    # Truncate trailing odd byte when 8192-byte sample splits a 2-byte code unit
    aligned = sample[: len(sample) - (len(sample) % 2)]
    try:
        decoded = aligned.decode("utf-16")
    except UnicodeDecodeError:
        return False
    if "\x00" in decoded:
        return False
    return True


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


def validate_archive_safety(path: Path, *, extension: str | None = None) -> str | None:
    """Validate ZIP/OOXML archives against corruption, zip-slip, spoofed headers, and zip bombs."""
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
                declared_uncompressed = max(0, int(info.file_size))
                total_compressed += max(0, int(info.compress_size))
                if total_uncompressed + declared_uncompressed > max_uncompressed:
                    return (
                        f"archive uncompressed size exceeds limit "
                        f"({total_uncompressed + declared_uncompressed} > {max_uncompressed} bytes)"
                    )
                if not info.is_dir():
                    with zf.open(info, "r") as member_fp:
                        while True:
                            chunk = member_fp.read(_ARCHIVE_READ_CHUNK_BYTES)
                            if not chunk:
                                break
                            total_uncompressed += len(chunk)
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
