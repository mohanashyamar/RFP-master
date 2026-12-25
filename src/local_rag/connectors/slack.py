"""Slack Web API connector with channel history, threads, and private-channel ACL extraction."""

from __future__ import annotations

from typing import Any

from local_rag.connectors.base import (
    BaseConnector,
    ConnectionTestResult,
    ConnectorDocument,
    ConnectorError,
    SyncCursor,
)

_SLACK_API_BASE = "https://slack.com/api"


class SlackConnector(BaseConnector):
    """Syncs Slack channel conversations, threads, and private-channel member ACLs."""

    connector_type = "slack"

    def _headers(self) -> dict[str, str]:
        token = str(
            self.creds.get("bot_token")
            or self.creds.get("token")
            or self.creds.get("access_token")
            or ""
        ).strip()
        if not token:
            raise ConnectorError("Slack connector requires a bot_token credential.")
        return {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    def _base_url(self) -> str:
        return str(self.cfg.get("api_base_url") or _SLACK_API_BASE).rstrip("/")

    def _slack_get(
        self,
        method_name: str,
        headers: dict[str, str],
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        resp = self._request_with_retry(
            "GET",
            f"{self._base_url()}/{method_name}",
            headers=headers,
            params=params,
        )
        if resp.status_code != 200:
            raise ConnectorError(f"Slack {method_name} failed: HTTP {resp.status_code}")
        data = resp.json() or {}
        if not data.get("ok"):
            raise ConnectorError(f"Slack {method_name} error: {data.get('error') or 'unknown'}")
        return data

    def test_connection(self) -> ConnectionTestResult:
        try:
            headers = self._headers()
            data = self._slack_get("auth.test", headers)
        except ConnectorError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))

        return ConnectionTestResult(
            ok=True,
            message=f"Connected to Slack workspace {data.get('team') or 'workspace'}.",
            details={"team": data.get("team", ""), "user": data.get("user", "")},
        )

    def _resolve_user_email(
        self,
        user_id: str,
        headers: dict[str, str],
        user_cache: dict[str, str],
    ) -> str:
        if user_id in user_cache:
            return user_cache[user_id]
        try:
            data = self._slack_get("users.info", headers, {"user": user_id})
            profile = (data.get("user") or {}).get("profile") or {}
            email = str(profile.get("email") or "").strip().lower()
        except ConnectorError:
            email = ""
        user_cache[user_id] = email
        return email

    def _resolve_private_channel_acl(
        self,
        channel_id: str,
        headers: dict[str, str],
        user_cache: dict[str, str],
    ) -> tuple[str, ...]:
        emails: list[str] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {"channel": channel_id, "limit": 200}
            if cursor:
                params["cursor"] = cursor
            data = self._slack_get("conversations.members", headers, params)
            for member_id in data.get("members") or []:
                email = self._resolve_user_email(str(member_id), headers, user_cache)
                if email:
                    emails.append(email)
            cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
            if not cursor:
                break
        return tuple(sorted(set(emails)))

    def _fetch_thread_replies(
        self,
        channel_id: str,
        thread_ts: str,
        headers: dict[str, str],
    ) -> list[dict[str, Any]]:
        data = self._slack_get(
            "conversations.replies",
            headers,
            {"channel": channel_id, "ts": thread_ts, "limit": 100},
        )
        msgs = data.get("messages") or []
        return [m for m in msgs if str(m.get("ts") or "") != thread_ts]

    def fetch_changes(
        self,
        cursor: SyncCursor | None = None,
        *,
        full_sync: bool = False,
    ) -> tuple[list[ConnectorDocument], SyncCursor]:
        headers = self._headers()
        configured_channels = self.cfg.get("channel_ids") or []
        if isinstance(configured_channels, str):
            configured_channels = [c.strip() for c in configured_channels.split(",") if c.strip()]
        allowed_channel_ids = {str(c).strip() for c in configured_channels if str(c).strip()}

        prev_channel_cursors: dict[str, str] = {}
        if not full_sync and cursor is not None:
            raw_map = cursor.extra.get("channels")
            if isinstance(raw_map, dict):
                prev_channel_cursors = {str(k): str(v) for k, v in raw_map.items()}

        channels: list[dict[str, Any]] = []
        list_cursor: str | None = None
        while True:
            params: dict[str, Any] = {
                "types": "public_channel,private_channel",
                "exclude_archived": "true",
                "limit": 200,
            }
            if list_cursor:
                params["cursor"] = list_cursor
            data = self._slack_get("conversations.list", headers, params)
            for ch in data.get("channels") or []:
                cid = str(ch.get("id") or "")
                if not cid:
                    continue
                if allowed_channel_ids and cid not in allowed_channel_ids:
                    continue
                channels.append(ch)
            list_cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
            if not list_cursor:
                break

        docs: list[ConnectorDocument] = []
        next_channel_cursors = dict(prev_channel_cursors)
        user_cache: dict[str, str] = {}
        max_global_ts = "" if full_sync or cursor is None else cursor.value

        for ch in channels:
            cid = str(ch["id"])
            cname = str(ch.get("name") or cid)
            is_private = bool(ch.get("is_private"))
            acl_emails = (
                self._resolve_private_channel_acl(cid, headers, user_cache) if is_private else ()
            )
            visibility = "restricted" if is_private else "open"

            oldest = prev_channel_cursors.get(cid, "")
            hist_cursor: str | None = None
            channel_max_ts = oldest

            while True:
                params = {"channel": cid, "limit": 100}
                if oldest:
                    params["oldest"] = oldest
                if hist_cursor:
                    params["cursor"] = hist_cursor
                hist = self._slack_get("conversations.history", headers, params)

                for msg in hist.get("messages") or []:
                    ts = str(msg.get("ts") or "")
                    if not ts:
                        continue
                    if oldest and ts == oldest:
                        continue
                    if ts > channel_max_ts:
                        channel_max_ts = ts
                    if ts > max_global_ts:
                        max_global_ts = ts

                    if msg.get("subtype") in ("message_deleted", "tombstone"):
                        del_ts = str(msg.get("deleted_ts") or ts)
                        docs.append(
                            ConnectorDocument(
                                external_id=f"slack:{cid}:{del_ts}",
                                title=f"#{cname} ({del_ts})",
                                deleted=True,
                            )
                        )
                        continue

                    text = str(msg.get("text") or "").strip()
                    if not text:
                        continue
                    author = str(msg.get("user") or "bot")
                    lines = [f"# Slack #{cname}", f"**{author}** ({ts}): {text}"]

                    if int(msg.get("reply_count") or 0) > 0:
                        replies = self._fetch_thread_replies(cid, ts, headers)
                        if replies:
                            lines.append("")
                            lines.append("## Thread Replies")
                            for rep in replies:
                                r_user = str(rep.get("user") or "bot")
                                r_text = str(rep.get("text") or "").strip()
                                if r_text:
                                    lines.append(f"- **{r_user}**: {r_text}")

                    docs.append(
                        ConnectorDocument(
                            external_id=f"slack:{cid}:{ts}",
                            title=f"#{cname} message {ts}",
                            content="\n".join(lines),
                            content_type="text/markdown",
                            source_url=f"https://slack.com/archives/{cid}/p{ts.replace('.', '')}",
                            updated_at=ts,
                            acl_emails=acl_emails,
                            visibility=visibility,
                            metadata={"channel_id": cid, "channel_name": cname, "ts": ts},
                        )
                    )

                hist_cursor = (hist.get("response_metadata") or {}).get("next_cursor") or ""
                if not hist_cursor:
                    break

            if channel_max_ts:
                next_channel_cursors[cid] = channel_max_ts

        return docs, SyncCursor(value=max_global_ts, extra={"channels": next_channel_cursors})
