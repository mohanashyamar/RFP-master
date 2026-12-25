"""Notion REST API connector with recursive block-to-Markdown rendering and cursor sync."""

from __future__ import annotations

from typing import Any

from local_rag.connectors.base import (
    BaseConnector,
    ConnectionTestResult,
    ConnectorDocument,
    ConnectorError,
    SyncCursor,
)

_NOTION_API_BASE = "https://api.notion.com/v1"
_NOTION_VERSION = "2022-06-28"
_MAX_BLOCK_DEPTH = 6


def _rich_text_to_md(rich_text: Any) -> str:
    if not isinstance(rich_text, list):
        return ""
    parts: list[str] = []
    for seg in rich_text:
        if not isinstance(seg, dict):
            continue
        text = str(seg.get("plain_text") or "")
        if not text:
            continue
        ann = seg.get("annotations") or {}
        href = seg.get("href")
        if ann.get("code"):
            text = f"`{text}`"
        if ann.get("bold"):
            text = f"**{text}**"
        if ann.get("italic"):
            text = f"*{text}*"
        if href:
            text = f"[{text}]({href})"
        parts.append(text)
    return "".join(parts)


def _extract_page_title(page: dict[str, Any]) -> str:
    props = page.get("properties") or {}
    if isinstance(props, dict):
        for prop in props.values():
            if isinstance(prop, dict) and prop.get("type") == "title":
                title = _rich_text_to_md(prop.get("title"))
                if title.strip():
                    return title.strip()
    return str(page.get("id") or "Untitled Notion Page")


class NotionConnector(BaseConnector):
    """Syncs Notion pages and renders nested block trees cleanly to Markdown."""

    connector_type = "notion"

    def _headers(self) -> dict[str, str]:
        token = str(
            self.creds.get("api_key")
            or self.creds.get("token")
            or self.creds.get("integration_token")
            or ""
        ).strip()
        if not token:
            raise ConnectorError("Notion connector requires an api_key credential.")
        return {
            "Authorization": f"Bearer {token}",
            "Notion-Version": str(self.cfg.get("notion_version") or _NOTION_VERSION),
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _base_url(self) -> str:
        return str(self.cfg.get("api_base_url") or _NOTION_API_BASE).rstrip("/")

    def test_connection(self) -> ConnectionTestResult:
        try:
            headers = self._headers()
        except ConnectorError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))

        resp = self._request_with_retry("GET", f"{self._base_url()}/users/me", headers=headers)
        if resp.status_code != 200:
            return ConnectionTestResult(
                ok=False,
                message=f"Notion API returned HTTP {resp.status_code}.",
            )
        bot = resp.json() or {}
        return ConnectionTestResult(
            ok=True,
            message=f"Connected to Notion as {bot.get('name') or 'integration'}.",
            details={"bot_id": bot.get("id", ""), "name": bot.get("name", "")},
        )

    def _fetch_block_children(
        self,
        block_id: str,
        headers: dict[str, str],
        *,
        depth: int = 0,
    ) -> list[str]:
        if depth > _MAX_BLOCK_DEPTH:
            return []
        lines: list[str] = []
        start_cursor: str | None = None
        table_row_idx = 0

        while True:
            params: dict[str, Any] = {"page_size": 100}
            if start_cursor:
                params["start_cursor"] = start_cursor
            resp = self._request_with_retry(
                "GET",
                f"{self._base_url()}/blocks/{block_id}/children",
                headers=headers,
                params=params,
            )
            if resp.status_code != 200:
                break
            payload = resp.json() or {}
            blocks = payload.get("results") or []
            indent = "  " * depth

            for blk in blocks:
                btype = str(blk.get("type") or "")
                data = blk.get(btype) or {}
                text = _rich_text_to_md(data.get("rich_text"))

                if btype == "heading_1":
                    lines.append(f"# {text}")
                elif btype == "heading_2":
                    lines.append(f"## {text}")
                elif btype == "heading_3":
                    lines.append(f"### {text}")
                elif btype == "paragraph":
                    if text:
                        lines.append(f"{indent}{text}")
                elif btype == "bulleted_list_item":
                    lines.append(f"{indent}- {text}")
                elif btype == "numbered_list_item":
                    lines.append(f"{indent}1. {text}")
                elif btype == "to_do":
                    mark = "x" if data.get("checked") else " "
                    lines.append(f"{indent}- [{mark}] {text}")
                elif btype == "quote":
                    lines.append(f"{indent}> {text}")
                elif btype == "callout":
                    lines.append(f"{indent}> {text}")
                elif btype == "code":
                    lang = str(data.get("language") or "")
                    lines.append(f"```{lang}\n{text}\n```")
                elif btype == "table_row":
                    cells = data.get("cells") or []
                    rendered = [_rich_text_to_md(c).replace("|", "\\|") for c in cells]
                    lines.append("| " + " | ".join(rendered) + " |")
                    if table_row_idx == 0 and rendered:
                        lines.append("| " + " | ".join(["---"] * len(rendered)) + " |")
                    table_row_idx += 1
                elif btype == "divider":
                    lines.append("---")
                elif text:
                    lines.append(f"{indent}{text}")

                if blk.get("has_children") and blk.get("id"):
                    child_lines = self._fetch_block_children(
                        str(blk["id"]),
                        headers,
                        depth=depth + (0 if btype == "table" else 1),
                    )
                    lines.extend(child_lines)

            if not payload.get("has_more"):
                break
            start_cursor = payload.get("next_cursor")

        return lines

    def fetch_changes(
        self,
        cursor: SyncCursor | None = None,
        *,
        full_sync: bool = False,
    ) -> tuple[list[ConnectorDocument], SyncCursor]:
        headers = self._headers()
        since = "" if full_sync or cursor is None else cursor.value.strip()
        max_pages = max(1, min(int(self.cfg.get("max_pages") or 100), 500))
        query = str(self.cfg.get("query") or "").strip()

        docs: list[ConnectorDocument] = []
        latest_edited = since
        start_cursor: str | None = None
        stop_paging = False

        while len(docs) < max_pages and not stop_paging:
            body: dict[str, Any] = {
                "filter": {"property": "object", "value": "page"},
                "sort": {"direction": "descending", "timestamp": "last_edited_time"},
                "page_size": min(50, max_pages - len(docs)),
            }
            if query:
                body["query"] = query
            if start_cursor:
                body["start_cursor"] = start_cursor

            resp = self._request_with_retry(
                "POST",
                f"{self._base_url()}/search",
                headers=headers,
                json_body=body,
            )
            if resp.status_code != 200:
                raise ConnectorError(f"Notion search failed: HTTP {resp.status_code}")

            payload = resp.json() or {}
            pages = payload.get("results") or []
            for page in pages:
                page_id = str(page.get("id") or "").strip()
                if not page_id:
                    continue
                edited = str(page.get("last_edited_time") or "")
                if since and edited and edited <= since:
                    stop_paging = True
                    break
                if edited and edited > latest_edited:
                    latest_edited = edited

                title = _extract_page_title(page)
                url = str(page.get("url") or f"https://www.notion.so/{page_id.replace('-', '')}")

                if bool(page.get("archived")) or bool(page.get("in_trash")):
                    docs.append(
                        ConnectorDocument(
                            external_id=f"notion:{page_id}",
                            title=title,
                            source_url=url,
                            updated_at=edited,
                            deleted=True,
                        )
                    )
                    continue

                lines = self._fetch_block_children(page_id, headers)
                markdown = f"# {title}\n\n" + "\n\n".join(ln for ln in lines if ln.strip())
                docs.append(
                    ConnectorDocument(
                        external_id=f"notion:{page_id}",
                        title=title,
                        content=markdown.strip(),
                        content_type="text/markdown",
                        source_url=url,
                        updated_at=edited,
                        visibility="open",
                        metadata={"notion_page_id": page_id},
                    )
                )

            if not payload.get("has_more"):
                break
            start_cursor = payload.get("next_cursor")

        return docs, SyncCursor(value=latest_edited)
