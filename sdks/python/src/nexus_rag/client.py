"""Synchronous Nexus RAG client."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, BinaryIO

import httpx

from nexus_rag import _paths
from nexus_rag._payloads import generate_payload, org_query_payload, search_payload, start_ingest_payload, upload_files
from nexus_rag.errors import NexusTimeoutError
from nexus_rag.models import (
    Answer,
    ApiKeyCreated,
    HealthLive,
    HealthReady,
    HealthStatus,
    IngestJob,
    IngestStartResult,
    IngestUploadResult,
    KnowledgeBaseStatus,
    ProjectList,
    RetrievalFilters,
    SearchResult,
    StreamEvent,
    TokenPair,
)
from nexus_rag.pagination import collect_items, page_by_limit
from nexus_rag.retry import RetryConfig
from nexus_rag.transport import SyncTransport


class NexusClient:
    """Official synchronous client for the Nexus RAG Platform API."""

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:8000",
        api_key: str | None = None,
        access_token: str | None = None,
        org_id: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._transport = SyncTransport(
            base_url=base_url,
            api_key=api_key,
            access_token=access_token,
            org_id=org_id,
            timeout=timeout,
            retry=RetryConfig(max_retries=max_retries),
            client=http_client,
        )

    @property
    def org_id(self) -> str | None:
        return self._transport.org_id

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> NexusClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def live(self) -> HealthLive:
        return HealthLive.model_validate(self._transport.request("GET", "/api/health/live"))

    def ready(self) -> HealthReady:
        return HealthReady.model_validate(self._transport.request("GET", "/api/health/ready"))

    def health(self) -> HealthStatus:
        return HealthStatus.model_validate(self._transport.request("GET", "/api/health"))

    def status(self) -> KnowledgeBaseStatus:
        return KnowledgeBaseStatus.model_validate(self._transport.request("GET", "/api/status"))

    def login(self, email: str, password: str, *, mfa_code: str | None = None) -> TokenPair:
        body: dict[str, Any] = {"email": email, "password": password}
        if mfa_code:
            body["mfa_code"] = mfa_code
        tokens = TokenPair.model_validate(self._transport.request("POST", "/api/auth/login", json=body))
        self._transport.set_access_token(tokens.access_token)
        return tokens

    def login_vendor(self, username: str, password: str) -> TokenPair:
        tokens = TokenPair.model_validate(
            self._transport.request("POST", "/api/auth/login/vendor", json={"username": username, "password": password})
        )
        self._transport.set_access_token(tokens.access_token)
        return tokens

    def login_org(self, username: str, password: str, org_id: str) -> TokenPair:
        tokens = TokenPair.model_validate(
            self._transport.request(
                "POST",
                "/api/auth/login/org",
                json={"username": username, "password": password, "org_id": org_id},
            )
        )
        self._transport.set_access_token(tokens.access_token)
        self._transport.org_id = org_id
        return tokens

    def refresh(self, refresh_token: str) -> TokenPair:
        tokens = TokenPair.model_validate(
            self._transport.request("POST", "/api/auth/refresh", json={"refresh_token": refresh_token})
        )
        self._transport.set_access_token(tokens.access_token)
        return tokens

    def logout(self, refresh_token: str | None = None) -> Any:
        body = {"refresh_token": refresh_token} if refresh_token else None
        result = self._transport.request("POST", "/api/auth/logout", json=body)
        self._transport.set_access_token(None)
        return result

    def me(self) -> dict[str, Any]:
        return self._transport.request("GET", "/api/auth/me")

    def list_organizations(self) -> dict[str, Any]:
        return self._transport.request("GET", "/api/organizations")

    def list_org_projects(self, org_id: str | None = None) -> dict[str, Any]:
        return self._transport.request("GET", _paths.org(self._require_org(org_id), "/projects"))

    def connection_details(self, org_id: str | None = None) -> dict[str, Any]:
        return self._transport.request("GET", _paths.org(self._require_org(org_id), "/connection-details"))

    def cursor_mcp_config(self) -> dict[str, Any]:
        return self._transport.request("GET", "/api/mcp/cursor-config")

    def list_projects(self, org_id: str | None = None) -> ProjectList:
        params = {"org_id": org_id or self._transport.org_id}
        return ProjectList.model_validate(self._transport.request("GET", "/api/projects", params=params))

    def create_project(self, project_id: str, **fields: Any) -> dict[str, Any]:
        body = {"project_id": project_id, **{k: v for k, v in fields.items() if v is not None}}
        return self._transport.request("POST", "/api/projects", json=body)

    def get_project(self, project_id: str) -> dict[str, Any]:
        return self._transport.request("GET", _paths.project(project_id))

    def update_project(self, project_id: str, **fields: Any) -> dict[str, Any]:
        return self._transport.request("PATCH", _paths.project(project_id), json=fields)

    def delete_project(self, project_id: str, *, hard: bool = True) -> dict[str, Any]:
        return self._transport.request("DELETE", _paths.project(project_id), params={"hard": hard})

    def apply_project(self, project_id: str) -> dict[str, Any]:
        return self._transport.request("POST", _paths.project(project_id, "/apply"))

    def upload(
        self,
        project_id: str,
        files: list[str | Path | tuple[str, BinaryIO | bytes]],
    ) -> IngestUploadResult:
        payload = self._transport.request(
            "POST",
            _paths.project(project_id, "/ingest/upload"),
            files=upload_files(files),
        )
        return IngestUploadResult.model_validate(payload)

    def list_ingest_files(self, project_id: str) -> list[dict[str, Any]]:
        payload = self._transport.request("GET", _paths.project(project_id, "/ingest/files"))
        return collect_items(payload, "files")

    def start_ingest(
        self,
        project_id: str,
        *,
        idempotency_key: str | None = None,
        **fields: Any,
    ) -> IngestStartResult:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        payload = self._transport.request(
            "POST",
            _paths.project(project_id, "/ingest/start"),
            json=start_ingest_payload(**fields),
            headers=headers,
        )
        return IngestStartResult.model_validate(payload)

    def ingest_job(self, project_id: str) -> IngestJob:
        return IngestJob.model_validate(self._transport.request("GET", _paths.project(project_id, "/ingest/job")))

    def wait_for_ingest(
        self,
        project_id: str,
        *,
        timeout: float = 600.0,
        poll_interval: float = 1.0,
    ) -> IngestJob:
        deadline = time.monotonic() + timeout
        while True:
            job = self.ingest_job(project_id)
            if job.is_terminal:
                return job
            if time.monotonic() >= deadline:
                raise NexusTimeoutError(f"Ingest for {project_id} did not finish within {timeout}s")
            time.sleep(poll_interval)

    def ingest_and_wait(
        self,
        project_id: str,
        files: list[str | Path | tuple[str, BinaryIO | bytes]],
        **fields: Any,
    ) -> IngestJob:
        self.upload(project_id, files)
        self.start_ingest(project_id, **fields)
        return self.wait_for_ingest(project_id)

    def cancel_ingest(self, project_id: str) -> dict[str, Any]:
        return self._transport.request("POST", _paths.project(project_id, "/ingest/cancel"))

    def pause_ingest(self, project_id: str) -> dict[str, Any]:
        return self._transport.request("POST", _paths.project(project_id, "/ingest/pause"))

    def resume_ingest(self, project_id: str, job_id: str) -> dict[str, Any]:
        return self._transport.request(
            "POST",
            _paths.project(project_id, "/ingest/resume"),
            params={"job_id": job_id},
        )

    def delete_ingest_file(self, project_id: str, filename: str) -> dict[str, Any]:
        return self._transport.request("DELETE", _paths.project(project_id, f"/ingest/files/{_paths.q(filename)}"))

    def search(
        self,
        project_id: str,
        query: str,
        *,
        max_results: int = 5,
        query_variants: list[str] | None = None,
        filters: RetrievalFilters | dict[str, Any] | None = None,
    ) -> SearchResult:
        payload = self._transport.request(
            "POST",
            _paths.project(project_id, "/search"),
            json=search_payload(query, max_results=max_results, query_variants=query_variants, filters=filters),
        )
        return SearchResult.model_validate(payload)

    def search_org(
        self,
        query: str,
        *,
        org_id: str | None = None,
        max_results: int = 5,
        filters: RetrievalFilters | dict[str, Any] | None = None,
        **fields: Any,
    ) -> SearchResult:
        payload = self._transport.request(
            "POST",
            _paths.org(self._require_org(org_id), "/search"),
            json=org_query_payload(query, max_results=max_results, filters=filters, **fields),
        )
        return SearchResult.model_validate(payload)

    def ask(
        self,
        project_id: str,
        question: str,
        *,
        max_results: int = 5,
        query_variants: list[str] | None = None,
        filters: RetrievalFilters | dict[str, Any] | None = None,
        agentic: bool = False,
        agentic_max_steps: int = 3,
    ) -> Answer:
        payload = self._transport.request(
            "POST",
            _paths.project(project_id, "/generate"),
            json=generate_payload(
                question,
                max_results=max_results,
                query_variants=query_variants,
                agentic=agentic,
                agentic_max_steps=agentic_max_steps,
                filters=filters,
            ),
        )
        return Answer.model_validate(payload)

    def ask_org(
        self,
        question: str,
        *,
        org_id: str | None = None,
        max_results: int = 5,
        filters: RetrievalFilters | dict[str, Any] | None = None,
        **fields: Any,
    ) -> Answer:
        payload = self._transport.request(
            "POST",
            _paths.org(self._require_org(org_id), "/generate"),
            json={"question": question, "max_results": max_results, **org_query_payload(question, generate=True, filters=filters, **fields)},
        )
        return Answer.model_validate(payload)

    def ask_stream(
        self,
        project_id: str,
        question: str,
        *,
        max_results: int = 5,
        filters: RetrievalFilters | dict[str, Any] | None = None,
    ) -> Iterator[StreamEvent]:
        yield from self._transport.stream_sse(
            "POST",
            _paths.project(project_id, "/generate/stream"),
            json=generate_payload(question, max_results=max_results, filters=filters),
        )

    def ask_org_stream(
        self,
        question: str,
        *,
        org_id: str | None = None,
        max_results: int = 5,
        filters: RetrievalFilters | dict[str, Any] | None = None,
    ) -> Iterator[StreamEvent]:
        yield from self._transport.stream_sse(
            "POST",
            _paths.org(self._require_org(org_id), "/generate/stream"),
            json={"question": question, "max_results": max_results, **filters_or_empty(filters)},
        )

    def list_api_keys(self, org_id: str | None = None) -> list[dict[str, Any]]:
        payload = self._transport.request("GET", _paths.org(self._require_org(org_id), "/api-keys"))
        return collect_items(payload, "keys")

    def create_api_key(
        self,
        *,
        org_id: str | None = None,
        label: str | None = None,
        role: str = "member",
        expires_at: str | None = None,
    ) -> ApiKeyCreated:
        body = {k: v for k, v in {"label": label, "role": role, "expires_at": expires_at}.items() if v is not None}
        payload = self._transport.request("POST", _paths.org(self._require_org(org_id), "/api-keys"), json=body)
        return ApiKeyCreated.model_validate(payload)

    def revoke_api_key(self, key_id: int, *, org_id: str | None = None) -> dict[str, Any]:
        return self._transport.request("DELETE", _paths.org(self._require_org(org_id), f"/api-keys/{key_id}"))

    def rotate_api_key(self, key_id: int, *, org_id: str | None = None) -> ApiKeyCreated:
        payload = self._transport.request("POST", _paths.org(self._require_org(org_id), f"/api-keys/{key_id}/rotate"))
        return ApiKeyCreated.model_validate(payload)

    def list_my_api_keys(self, org_id: str | None = None) -> list[dict[str, Any]]:
        payload = self._transport.request("GET", _paths.org(self._require_org(org_id), "/my-api-keys"))
        return collect_items(payload, "keys")

    def create_my_api_key(self, *, org_id: str | None = None, label: str | None = None) -> ApiKeyCreated:
        body = {"label": label} if label else {}
        payload = self._transport.request("POST", _paths.org(self._require_org(org_id), "/my-api-keys"), json=body)
        return ApiKeyCreated.model_validate(payload)

    def list_audit_events(
        self,
        *,
        org_id: str | None = None,
        limit: int = 100,
        user_id: str | None = None,
        action: str | None = None,
    ) -> list[dict[str, Any]]:
        payload = self._transport.request(
            "GET",
            _paths.org(self._require_org(org_id), "/audit-events"),
            params={"limit": limit, "user_id": user_id, "action": action},
        )
        return collect_items(payload, "events")

    def list_all_audit_events(self, *, org_id: str | None = None, page_size: int = 100) -> list[dict[str, Any]]:
        return page_by_limit(lambda limit: self.list_audit_events(org_id=org_id, limit=limit), page_size=page_size)

    def _require_org(self, org_id: str | None) -> str:
        value = (org_id or self._transport.org_id or "").strip()
        if not value:
            raise ValueError("org_id is required (pass org_id=... or construct the client with org_id)")
        return value


def filters_or_empty(filters: RetrievalFilters | dict[str, Any] | None) -> dict[str, Any]:
    from nexus_rag._payloads import filters_payload

    return filters_payload(filters)
