"""ACL-checked document and page preview endpoint for citation highlighting."""

from __future__ import annotations

import os
import importlib.util
import re
import shutil
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from api.deps.org_scope import require_project_reader_in_org
from api.openapi_responses import RESPONSE_403, RESPONSE_404, RESPONSE_409, merge_responses
from api.safe_errors import ACCESS_DENIED_DETAIL
from local_rag.connectors.store_items import get_synced_item_by_doc_name

from local_rag.ingest.pdf_layout import render_pdf_page_png
from local_rag.ingest.pdf_layout_backends import extract_pdf_preview_page
from local_rag.logger import log
from local_rag.org.context import get_active_org_id
from local_rag.org.storage import resolve_project_org_context
from local_rag.project.context import project_uploads_dir
from local_rag.security.document_acl import (
    ACCESS_MODE_KEY,
    ACCESS_MODE_OPEN,
    ACCESS_READ_KEY,
    acl_fields_from_node,
    acl_fields_from_source,
    principal_may_read_chunk,
)
from local_rag.security.request_principal import get_request_principal
from local_rag.workspace.access import AccessDeniedError, assert_project_read_access
from local_rag.workspace.loader import load_workspace

router = APIRouter(prefix="/api/projects", tags=["projects"])

_MAX_STREAM_BYTES = 50 * 1024 * 1024
_DEFAULT_PREVIEW_MAX_BYTES = 25 * 1024 * 1024
_MAX_TEXT_PREVIEW_CHARS = 16_000
_TEXT_EXTENSIONS = frozenset({".txt", ".md", ".csv", ".tsv", ".json", ".html", ".htm", ".xml", ".yaml", ".yml"})
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")


def _preview_max_bytes() -> int:
    """Configurable preview size cap (PDF_PREVIEW_MAX_BYTES), bounded by the stream cap."""
    raw = os.getenv("PDF_PREVIEW_MAX_BYTES", "").strip()
    if not raw:
        return _DEFAULT_PREVIEW_MAX_BYTES
    try:
        value = int(raw)
    except ValueError:
        return _DEFAULT_PREVIEW_MAX_BYTES
    return value if value > 0 else _DEFAULT_PREVIEW_MAX_BYTES


def _enforce_preview_size_cap(file_path: Path) -> None:
    limit = _preview_max_bytes()
    try:
        size = file_path.stat().st_size
    except OSError as exc:
        raise HTTPException(status_code=404, detail="Document not found.") from exc
    if size > limit:
        raise HTTPException(
            status_code=413,
            detail=f"Document exceeds preview size limit ({limit} bytes).",
        )


def _has_png_renderer() -> bool:
    return (
        importlib.util.find_spec("fitz") is not None
        or importlib.util.find_spec("pypdfium2") is not None
        or shutil.which("pdftoppm") is not None
    )


def _safe_header_filename(name: str) -> str:
    cleaned = _SAFE_FILENAME_RE.sub("_", name).strip()
    return cleaned or "document.pdf"


def _assert_connector_document_read_acl(project_id: str, file_path: Path) -> None:
    """Enforce per-document connector ACLs for files synced under uploads/connectors/."""
    uploads_root = project_uploads_dir(project_id).resolve()
    try:
        rel = file_path.resolve().relative_to(uploads_root)
    except ValueError as exc:
        log.warning("[security] Preview file outside uploads root project_id=%s path=%s", project_id, file_path)
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc

    if not rel.parts or rel.parts[0] != "connectors":
        return

    connector_id = rel.parts[1] if len(rel.parts) >= 3 else None
    doc_name = file_path.name
    org_id, _node_id = resolve_project_org_context(project_id)
    resolved_org = (org_id or get_active_org_id() or "").strip()
    if not resolved_org:
        log.warning(
            "[security] Preview connector ACL fail-closed: missing org_id project_id=%s doc=%s",
            project_id,
            doc_name,
        )
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL)

    try:
        item = get_synced_item_by_doc_name(
            org_id=resolved_org,
            project_id=project_id,
            doc_name=doc_name,
            connector_id=connector_id,
        )
    except Exception as exc:
        log.warning(
            "[security] Preview connector ACL lookup failed (fail-closed) project_id=%s doc=%s: %s",
            project_id,
            doc_name,
            exc,
        )
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc

    if item is None:
        log.warning(
            "[security] Preview connector ACL fail-closed: no synced item metadata project_id=%s doc=%s",
            project_id,
            doc_name,
        )
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL)

    raw_acl = item.get("acl") if isinstance(item.get("acl"), dict) else {}
    visibility = str(item.get("visibility") or raw_acl.get("visibility") or ACCESS_MODE_OPEN)
    acl_emails = raw_acl.get("acl_emails") if isinstance(raw_acl.get("acl_emails"), list) else ()
    acl_roles = raw_acl.get("acl_roles") if isinstance(raw_acl.get("acl_roles"), list) else ()
    try:
        acl_fields = acl_fields_from_source(
            visibility=visibility,
            acl_emails=acl_emails,
            acl_roles=acl_roles,
        )
    except Exception as exc:
        log.warning(
            "[security] Preview connector ACL build failed (fail-closed) project_id=%s doc=%s: %s",
            project_id,
            doc_name,
            exc,
        )
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc

    if not principal_may_read_chunk(
        access_mode=acl_fields.get(ACCESS_MODE_KEY, ACCESS_MODE_OPEN),
        access_read=acl_fields.get(ACCESS_READ_KEY, ""),
        principal=get_request_principal(),
    ):
        log.warning(
            "[security] Preview connector document ACL denied project_id=%s connector_id=%s doc=%s",
            project_id,
            connector_id,
            doc_name,
        )
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL)


def _assert_document_read_acl(project_id: str, file_path: Path | None = None) -> None:
    try:
        assert_project_read_access(project_id)
    except AccessDeniedError as exc:
        log.warning("[security] Preview project access denied project_id=%s reason=%s", project_id, exc)
        raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc

    _org_id, node_id = resolve_project_org_context(project_id)
    if node_id:
        try:
            ws = load_workspace()
            node = ws.node_by_id(node_id)
            acl_fields = acl_fields_from_node(node)
        except Exception as exc:
            log.warning("[security] Preview ACL check failed project_id=%s: %s", project_id, exc)
            raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL) from exc

        if not principal_may_read_chunk(
            access_mode=acl_fields.get(ACCESS_MODE_KEY, ACCESS_MODE_OPEN),
            access_read=acl_fields.get(ACCESS_READ_KEY, ""),
            principal=get_request_principal(),
        ):
            raise HTTPException(status_code=403, detail=ACCESS_DENIED_DETAIL)

    if file_path is not None:
        _assert_connector_document_read_acl(project_id, file_path)


def _basename_matches(uploads_root: Path, name: str) -> list[Path]:
    """Distinct files under uploads_root whose literal basename equals name (containment-checked)."""
    found: dict[Path, None] = {}
    for candidate in uploads_root.rglob("*"):
        if candidate.name != name:
            continue
        try:
            cand_resolved = candidate.resolve()
        except OSError:
            continue
        if cand_resolved.is_relative_to(uploads_root) and cand_resolved.is_file():
            found.setdefault(cand_resolved, None)
    return sorted(found)


def _resolve_safe_document_path(project_id: str, doc_name: str) -> Path:
    raw = (doc_name or "").strip()
    if not raw or "\x00" in raw or "\\" in raw or raw.startswith("/"):
        raise HTTPException(status_code=400, detail="Invalid document path.")
    rel = Path(raw)
    if rel.is_absolute() or any(part in ("..", "") for part in rel.parts):
        raise HTTPException(status_code=400, detail="Invalid document path.")

    uploads_root = project_uploads_dir(project_id).resolve()
    if not uploads_root.is_dir():
        raise HTTPException(status_code=404, detail="Document not found.")

    direct = uploads_root / rel
    try:
        resolved = direct.resolve()
    except OSError as exc:
        raise HTTPException(status_code=400, detail="Invalid document path.") from exc

    if not resolved.is_relative_to(uploads_root):
        raise HTTPException(status_code=403, detail="Invalid document path.")

    if resolved.is_file():
        return resolved

    # Allow lookup by basename inside uploads_root subdirectories when caller passes source filename.
    # Resolve only when the basename is unambiguous; several matches fail closed with 409 so a
    # caller can never be served an arbitrary same-named file from another subdirectory.
    if len(rel.parts) == 1:
        matches = _basename_matches(uploads_root, rel.name)
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            log.info(
                "Preview basename lookup ambiguous project_id=%s name=%s matches=%d",
                project_id,
                rel.name,
                len(matches),
            )
            raise HTTPException(
                status_code=409,
                detail="Multiple documents share this filename. Request the document by its relative path.",
            )

    raise HTTPException(status_code=404, detail="Document not found.")


def _build_json_preview(
    *,
    project_id: str,
    doc_name: str,
    file_path: Path,
    page: int,
) -> dict[str, Any]:
    ext = file_path.suffix.lower()
    if ext == ".pdf":
        layout = extract_pdf_preview_page(file_path, page)
        if layout.page_count > 0 and page > layout.page_count:
            raise HTTPException(status_code=404, detail=f"Page {page} not found (total pages: {layout.page_count}).")
        page_layout = layout.pages[0] if layout.pages else None
        has_img = _has_png_renderer() and layout.page_count > 0
        encoded_doc = quote(doc_name, safe="/")
        return {
            "project_id": project_id,
            "doc_name": file_path.name,
            "doc_type": "pdf",
            "page": page,
            "page_count": layout.page_count,
            "width": page_layout.width if page_layout else None,
            "height": page_layout.height if page_layout else None,
            "backend": layout.backend,
            "has_image_preview": has_img,
            "preview_image_url": (
                f"/api/projects/{quote(project_id, safe='')}/documents/{encoded_doc}/preview?page={page}&format=png"
                if has_img
                else None
            ),
            "text": page_layout.text if page_layout else "",
            "blocks": [b.to_dict() for b in page_layout.blocks] if page_layout else [],
        }

    text_excerpt = ""
    if ext in _TEXT_EXTENSIONS:
        try:
            text_excerpt = file_path.read_text(encoding="utf-8", errors="replace")[:_MAX_TEXT_PREVIEW_CHARS]
        except OSError:
            text_excerpt = ""
    return {
        "project_id": project_id,
        "doc_name": file_path.name,
        "doc_type": ext.lstrip(".") or "file",
        "page": 1,
        "page_count": 1,
        "width": None,
        "height": None,
        "backend": "text" if text_excerpt else "metadata",
        "has_image_preview": False,
        "preview_image_url": None,
        "text": text_excerpt,
        "blocks": (
            [
                {
                    "page": 1,
                    "block_type": "paragraph",
                    "text": text_excerpt,
                    "markdown": text_excerpt,
                    "bboxes": [],
                    "section_heading": "",
                }
            ]
            if text_excerpt
            else []
        ),
    }


@router.get(
    "/{project_id}/documents/{doc_name:path}/preview",
    responses=merge_responses(RESPONSE_403, RESPONSE_404, RESPONSE_409),
)
def preview_project_document(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
    doc_name: str,
    page: int = Query(default=1, ge=1, le=5000, description="1-indexed page number"),
    format: Literal["json", "pdf", "png"] = Query(default="json", description="Preview output format"),
) -> Any:
    """Return ACL-checked document page layout metadata, rendered PNG, or inline PDF stream."""
    _assert_document_read_acl(project_id)
    file_path = _resolve_safe_document_path(project_id, doc_name)
    _assert_connector_document_read_acl(project_id, file_path)
    ext = file_path.suffix.lower()

    if format == "pdf":
        if ext != ".pdf":
            raise HTTPException(status_code=400, detail="PDF stream format is only available for PDF documents.")
        if file_path.stat().st_size > min(_MAX_STREAM_BYTES, _preview_max_bytes()):
            raise HTTPException(status_code=413, detail="Document exceeds preview size limit.")
        safe_name = _safe_header_filename(file_path.name)
        return Response(
            content=file_path.read_bytes(),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'inline; filename="{safe_name}"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, max-age=300",
            },
        )

    if format == "png":
        if ext != ".pdf":
            raise HTTPException(status_code=400, detail="PNG page preview is only available for PDF documents.")
        _enforce_preview_size_cap(file_path)
        png_bytes = render_pdf_page_png(file_path, page)
        if not png_bytes:
            raise HTTPException(status_code=404, detail=f"Unable to render page {page} for preview.")
        return Response(
            content=png_bytes,
            media_type="image/png",
            headers={
                "Content-Disposition": "inline",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, max-age=300",
            },
        )

    if ext == ".pdf":
        _enforce_preview_size_cap(file_path)
    return _build_json_preview(
        project_id=project_id,
        doc_name=doc_name,
        file_path=file_path,
        page=page,
    )
