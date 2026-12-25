"""Google Drive API v3 connector with incremental cursor, Workspace export, and ACL extraction."""

from __future__ import annotations

from typing import Any

from local_rag.connectors.base import (
    BaseConnector,
    ConnectionTestResult,
    ConnectorDocument,
    ConnectorError,
    SyncCursor,
)

_DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"

_GOOGLE_EXPORT_MIME: dict[str, str] = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
    "application/vnd.google-apps.presentation": "text/plain",
}

_SKIP_MIME_TYPES = frozenset({
    "application/vnd.google-apps.folder",
    "application/vnd.google-apps.shortcut",
})


class GoogleDriveConnector(BaseConnector):
    """Syncs files and source permissions from Google Drive API v3."""

    connector_type = "google_drive"

    def _headers(self) -> dict[str, str]:
        token = str(
            self.creds.get("access_token")
            or self.creds.get("oauth_token")
            or self.creds.get("token")
            or ""
        ).strip()
        if not token:
            raise ConnectorError("Google Drive connector requires an access_token credential.")
        return {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    def _base_url(self) -> str:
        return str(self.cfg.get("api_base_url") or _DRIVE_API_BASE).rstrip("/")

    def test_connection(self) -> ConnectionTestResult:
        try:
            headers = self._headers()
        except ConnectorError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))

        resp = self._request_with_retry(
            "GET",
            f"{self._base_url()}/about",
            headers=headers,
            params={"fields": "user(emailAddress,displayName)"},
        )
        if resp.status_code != 200:
            return ConnectionTestResult(
                ok=False,
                message=f"Google Drive API returned HTTP {resp.status_code}.",
            )
        user = (resp.json() or {}).get("user") or {}
        return ConnectionTestResult(
            ok=True,
            message=f"Connected to Google Drive as {user.get('emailAddress') or 'authenticated user'}.",
            details={"email": user.get("emailAddress", ""), "name": user.get("displayName", "")},
        )

    def _fetch_permissions(self, file_id: str, headers: dict[str, str]) -> tuple[str, tuple[str, ...]]:
        resp = self._request_with_retry(
            "GET",
            f"{self._base_url()}/files/{file_id}/permissions",
            headers=headers,
            params={"fields": "permissions(type,role,emailAddress)"},
        )
        if resp.status_code != 200:
            return "open", ()
        perms = (resp.json() or {}).get("permissions") or []
        emails: list[str] = []
        for perm in perms:
            ptype = str(perm.get("type") or "").lower()
            if ptype == "anyone":
                return "open", ()
            email = str(perm.get("emailAddress") or "").strip().lower()
            if email:
                emails.append(email)
        if emails:
            return "restricted", tuple(sorted(set(emails)))
        return "open", ()

    def _download_file_content(
        self,
        file_id: str,
        mime_type: str,
        headers: dict[str, str],
    ) -> tuple[str, str]:
        if mime_type in _GOOGLE_EXPORT_MIME:
            export_mime = _GOOGLE_EXPORT_MIME[mime_type]
            resp = self._request_with_retry(
                "GET",
                f"{self._base_url()}/files/{file_id}/export",
                headers=headers,
                params={"mimeType": export_mime},
            )
            if resp.status_code != 200:
                raise ConnectorError(f"Drive export failed for {file_id}: HTTP {resp.status_code}")
            return resp.text, export_mime

        resp = self._request_with_retry(
            "GET",
            f"{self._base_url()}/files/{file_id}",
            headers=headers,
            params={"alt": "media"},
        )
        if resp.status_code != 200:
            raise ConnectorError(f"Drive download failed for {file_id}: HTTP {resp.status_code}")
        return resp.content.decode("utf-8", errors="replace"), mime_type or "text/plain"

    def fetch_changes(
        self,
        cursor: SyncCursor | None = None,
        *,
        full_sync: bool = False,
    ) -> tuple[list[ConnectorDocument], SyncCursor]:
        headers = self._headers()
        since = "" if full_sync or cursor is None else cursor.value.strip()
        folder_id = str(self.cfg.get("folder_id") or "").strip()
        max_files = max(1, min(int(self.cfg.get("max_files") or 200), 1000))

        q_parts: list[str] = []
        if folder_id:
            q_parts.append(f"'{folder_id}' in parents")
        if since:
            q_parts.append(f"modifiedTime > '{since}'")
        else:
            q_parts.append("trashed = false")

        docs: list[ConnectorDocument] = []
        latest_modified = since
        page_token: str | None = None

        while len(docs) < max_files:
            params: dict[str, Any] = {
                "pageSize": min(100, max_files - len(docs)),
                "fields": "nextPageToken,files(id,name,mimeType,modifiedTime,webViewLink,trashed)",
                "orderBy": "modifiedTime asc",
                "includeItemsFromAllDrives": "true",
                "supportsAllDrives": "true",
            }
            if q_parts:
                params["q"] = " and ".join(q_parts)
            if page_token:
                params["pageToken"] = page_token

            resp = self._request_with_retry(
                "GET",
                f"{self._base_url()}/files",
                headers=headers,
                params=params,
            )
            if resp.status_code != 200:
                raise ConnectorError(f"Google Drive files.list failed: HTTP {resp.status_code}")

            payload = resp.json() or {}
            files = payload.get("files") or []
            for item in files:
                file_id = str(item.get("id") or "").strip()
                if not file_id:
                    continue
                mime_type = str(item.get("mimeType") or "")
                if mime_type in _SKIP_MIME_TYPES:
                    continue
                modified = str(item.get("modifiedTime") or "")
                if modified and modified > latest_modified:
                    latest_modified = modified

                name = str(item.get("name") or file_id)
                web_link = str(item.get("webViewLink") or f"https://drive.google.com/file/d/{file_id}")

                if bool(item.get("trashed")):
                    docs.append(
                        ConnectorDocument(
                            external_id=f"gdrive:{file_id}",
                            title=name,
                            source_url=web_link,
                            updated_at=modified,
                            deleted=True,
                        )
                    )
                    continue

                content, out_mime = self._download_file_content(file_id, mime_type, headers)
                visibility, acl_emails = self._fetch_permissions(file_id, headers)
                docs.append(
                    ConnectorDocument(
                        external_id=f"gdrive:{file_id}",
                        title=name,
                        content=content,
                        content_type=out_mime,
                        source_url=web_link,
                        updated_at=modified,
                        acl_emails=acl_emails,
                        visibility=visibility,
                        metadata={"drive_file_id": file_id, "mime_type": mime_type},
                    )
                )

            page_token = payload.get("nextPageToken")
            if not page_token:
                break

        return docs, SyncCursor(value=latest_modified)
