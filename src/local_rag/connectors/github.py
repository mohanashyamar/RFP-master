"""GitHub REST API connector with tree/commits incremental sync, issues, and collaborator ACLs."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
from typing import Any

from local_rag.connectors.base import (
    BaseConnector,
    ConnectionTestResult,
    ConnectorDocument,
    ConnectorError,
    SyncCursor,
)

_GITHUB_API_BASE = "https://api.github.com"

_DEFAULT_EXTENSIONS = frozenset({
    ".md", ".mdx", ".txt", ".rst", ".py", ".ts", ".tsx", ".js", ".jsx",
    ".json", ".yaml", ".yml", ".toml", ".sql", ".go", ".rs", ".java",
})


class GitHubConnector(BaseConnector):
    """Syncs repository docs/code, commit diffs, issues, and private collaborator ACLs."""

    connector_type = "github"

    def _headers(self) -> dict[str, str]:
        token = str(
            self.creds.get("token")
            or self.creds.get("personal_access_token")
            or self.creds.get("access_token")
            or ""
        ).strip()
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _base_url(self) -> str:
        return str(self.cfg.get("api_base_url") or _GITHUB_API_BASE).rstrip("/")

    def _owner_repo(self) -> tuple[str, str]:
        owner = str(self.cfg.get("owner") or "").strip()
        repo = str(self.cfg.get("repo") or "").strip()
        if not owner or not repo:
            full = str(self.cfg.get("repository") or "").strip()
            if "/" in full:
                owner, repo = [part.strip() for part in full.split("/", 1)]
        if not owner or not repo:
            raise ConnectorError("GitHub connector requires 'owner' and 'repo' configuration.")
        return owner, repo

    def test_connection(self) -> ConnectionTestResult:
        try:
            owner, repo = self._owner_repo()
        except ConnectorError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))

        resp = self._request_with_retry(
            "GET",
            f"{self._base_url()}/repos/{owner}/{repo}",
            headers=self._headers(),
        )
        if resp.status_code != 200:
            return ConnectionTestResult(
                ok=False,
                message=f"GitHub API returned HTTP {resp.status_code} for {owner}/{repo}.",
            )
        data = resp.json() or {}
        return ConnectionTestResult(
            ok=True,
            message=f"Connected to GitHub repository {data.get('full_name') or f'{owner}/{repo}'}.",
            details={
                "full_name": data.get("full_name", f"{owner}/{repo}"),
                "private": bool(data.get("private")),
                "default_branch": data.get("default_branch", "main"),
            },
        )

    def _path_allowed(self, path: str, include_paths: list[str], exts: frozenset[str]) -> bool:
        norm = path.lstrip("/")
        if include_paths and not any(norm.startswith(p.lstrip("/")) for p in include_paths):
            return False
        dot_idx = norm.rfind(".")
        if dot_idx == -1:
            return False
        return norm[dot_idx:].lower() in exts

    def _fetch_repo_acl(
        self,
        owner: str,
        repo: str,
        headers: dict[str, str],
    ) -> tuple[str, tuple[str, ...]]:
        resp = self._request_with_retry(
            "GET",
            f"{self._base_url()}/repos/{owner}/{repo}",
            headers=headers,
        )
        if resp.status_code != 200:
            raise ConnectorError(f"GitHub repo metadata failed: HTTP {resp.status_code}")
        repo_meta = resp.json() or {}
        if not bool(repo_meta.get("private")):
            return "open", ()

        collab_resp = self._request_with_retry(
            "GET",
            f"{self._base_url()}/repos/{owner}/{repo}/collaborators",
            headers=headers,
            params={"per_page": 100},
        )
        emails: list[str] = []
        if collab_resp.status_code == 200:
            for user in collab_resp.json() or []:
                email = str(user.get("email") or "").strip().lower()
                login = str(user.get("login") or "").strip().lower()
                if email:
                    emails.append(email)
                elif login:
                    emails.append(login)
        return "restricted", tuple(sorted(set(emails)))

    def _fetch_file_content(
        self,
        owner: str,
        repo: str,
        path: str,
        branch: str,
        headers: dict[str, str],
    ) -> tuple[str, str]:
        resp = self._request_with_retry(
            "GET",
            f"{self._base_url()}/repos/{owner}/{repo}/contents/{path}",
            headers=headers,
            params={"ref": branch},
        )
        if resp.status_code != 200:
            raise ConnectorError(f"GitHub contents failed for {path}: HTTP {resp.status_code}")
        payload = resp.json() or {}
        raw_b64 = str(payload.get("content") or "")
        encoding = str(payload.get("encoding") or "")
        if encoding == "base64" and raw_b64:
            content = base64.b64decode(raw_b64).decode("utf-8", errors="replace")
        else:
            content = raw_b64
        html_url = str(payload.get("html_url") or f"https://github.com/{owner}/{repo}/blob/{branch}/{path}")
        return content, html_url

    def _fetch_issues(
        self,
        owner: str,
        repo: str,
        since: str,
        visibility: str,
        acl_emails: tuple[str, ...],
        headers: dict[str, str],
    ) -> tuple[list[ConnectorDocument], str]:
        docs: list[ConnectorDocument] = []
        latest_ts = since
        page = 1
        while page <= 10:
            params: dict[str, Any] = {"state": "all", "per_page": 50, "page": page}
            if since:
                params["since"] = since
            resp = self._request_with_retry(
                "GET",
                f"{self._base_url()}/repos/{owner}/{repo}/issues",
                headers=headers,
                params=params,
            )
            if resp.status_code != 200:
                break
            items = resp.json() or []
            if not items:
                break
            for issue in items:
                if "pull_request" in issue:
                    continue
                num = issue.get("number")
                updated = str(issue.get("updated_at") or "")
                if since and updated and updated <= since:
                    continue
                if updated and updated > latest_ts:
                    latest_ts = updated
                title = str(issue.get("title") or f"Issue #{num}")
                state = str(issue.get("state") or "open")
                labels = [str(lb.get("name") or "") for lb in (issue.get("labels") or []) if isinstance(lb, dict)]
                body = str(issue.get("body") or "")
                md = f"# Issue #{num}: {title}\n\n- State: {state}\n- Labels: {', '.join(labels) or 'none'}\n\n{body}"
                docs.append(
                    ConnectorDocument(
                        external_id=f"github:{owner}/{repo}:issue:{num}",
                        title=f"Issue #{num}: {title}",
                        content=md.strip(),
                        content_type="text/markdown",
                        source_url=str(issue.get("html_url") or f"https://github.com/{owner}/{repo}/issues/{num}"),
                        updated_at=updated,
                        acl_emails=acl_emails,
                        visibility=visibility,
                        metadata={"repo": f"{owner}/{repo}", "issue_number": num},
                    )
                )
            if len(items) < 50:
                break
            page += 1
        return docs, latest_ts

    def fetch_changes(
        self,
        cursor: SyncCursor | None = None,
        *,
        full_sync: bool = False,
    ) -> tuple[list[ConnectorDocument], SyncCursor]:
        owner, repo = self._owner_repo()
        headers = self._headers()
        branch = str(self.cfg.get("branch") or "main").strip()
        include_paths = [str(p).strip() for p in (self.cfg.get("include_paths") or []) if str(p).strip()]
        include_issues = bool(self.cfg.get("include_issues", True))
        raw_exts = self.cfg.get("allowed_extensions")
        exts = (
            frozenset(str(e).lower() if str(e).startswith(".") else f".{str(e).lower()}" for e in raw_exts)
            if raw_exts
            else _DEFAULT_EXTENSIONS
        )

        visibility, acl_emails = self._fetch_repo_acl(owner, repo, headers)
        since = "" if full_sync or cursor is None else cursor.value.strip()
        docs: list[ConnectorDocument] = []
        latest_ts = since

        if not since:
            tree_resp = self._request_with_retry(
                "GET",
                f"{self._base_url()}/repos/{owner}/{repo}/git/trees/{branch}",
                headers=headers,
                params={"recursive": "1"},
            )
            if tree_resp.status_code != 200:
                raise ConnectorError(f"GitHub git tree failed: HTTP {tree_resp.status_code}")
            for entry in (tree_resp.json() or {}).get("tree") or []:
                if entry.get("type") != "blob":
                    continue
                path = str(entry.get("path") or "")
                if not self._path_allowed(path, include_paths, exts):
                    continue
                content, html_url = self._fetch_file_content(owner, repo, path, branch, headers)
                docs.append(
                    ConnectorDocument(
                        external_id=f"github:{owner}/{repo}:file:{path}",
                        title=path,
                        content=content,
                        content_type="text/markdown" if path.endswith(".md") else "text/plain",
                        source_url=html_url,
                        acl_emails=acl_emails,
                        visibility=visibility,
                        metadata={"repo": f"{owner}/{repo}", "path": path, "branch": branch},
                    )
                )
            latest_ts = datetime.now(timezone.utc).isoformat()
        else:
            commits_resp = self._request_with_retry(
                "GET",
                f"{self._base_url()}/repos/{owner}/{repo}/commits",
                headers=headers,
                params={"sha": branch, "since": since, "per_page": 50},
            )
            if commits_resp.status_code != 200:
                raise ConnectorError(f"GitHub commits list failed: HTTP {commits_resp.status_code}")
            touched_files: dict[str, str] = {}
            for commit in commits_resp.json() or []:
                sha = str(commit.get("sha") or "")
                c_date = str(((commit.get("commit") or {}).get("committer") or {}).get("date") or "")
                if c_date and c_date > latest_ts:
                    latest_ts = c_date
                if not sha:
                    continue
                detail_resp = self._request_with_retry(
                    "GET",
                    f"{self._base_url()}/repos/{owner}/{repo}/commits/{sha}",
                    headers=headers,
                )
                if detail_resp.status_code != 200:
                    continue
                for fobj in (detail_resp.json() or {}).get("files") or []:
                    fname = str(fobj.get("filename") or "")
                    status = str(fobj.get("status") or "")
                    if fname and self._path_allowed(fname, include_paths, exts):
                        touched_files.setdefault(fname, status)

            for path, status in touched_files.items():
                if status == "removed":
                    docs.append(
                        ConnectorDocument(
                            external_id=f"github:{owner}/{repo}:file:{path}",
                            title=path,
                            deleted=True,
                        )
                    )
                    continue
                content, html_url = self._fetch_file_content(owner, repo, path, branch, headers)
                docs.append(
                    ConnectorDocument(
                        external_id=f"github:{owner}/{repo}:file:{path}",
                        title=path,
                        content=content,
                        content_type="text/markdown" if path.endswith(".md") else "text/plain",
                        source_url=html_url,
                        updated_at=latest_ts,
                        acl_emails=acl_emails,
                        visibility=visibility,
                        metadata={"repo": f"{owner}/{repo}", "path": path, "branch": branch},
                    )
                )

        if include_issues:
            issue_docs, issue_latest = self._fetch_issues(
                owner, repo, since, visibility, acl_emails, headers
            )
            docs.extend(issue_docs)
            if issue_latest and issue_latest > latest_ts:
                latest_ts = issue_latest

        return docs, SyncCursor(value=latest_ts)
