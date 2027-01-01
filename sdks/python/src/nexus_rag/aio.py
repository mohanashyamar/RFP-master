"""Asynchronous Nexus RAG client."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, BinaryIO

import httpx

from nexus_rag import _paths
from nexus_rag._payloads import (
    filters_payload,
    generate_payload,
    org_query_payload,
    search_payload,
    start_ingest_payload,
    upload_files,
)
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
from nexus_rag.pagination import collect_items
from nexus_rag.retry import RetryConfig
from nexus_rag.transport import AsyncTransport


class AsyncNexusClient:
    """Official asynchronous client for the Nexus RAG Platform API."""

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:8000",
        api_key: str | None = None,
        access_token: str | None = None,
        org_id: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._transport = AsyncTransport(
            base_url=base_url,
            api_key=api_key,
            access_token=access_token,
            org_id=org_id,
            timeout=timeout,
            retry=RetryConfig(max_retries=max_retries),
            client=http_client,
        )

    async def aclose(self) -> None:
        await self._transport.aclose()

    async def __aenter__(self) -> AsyncNexusClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def live(self) -> HealthLive:
        return HealthLive.model_validate(await self._transport.request("GET", "/api/health/live"))

    async def ready(self) -> HealthReady:
        return HealthReady.model_validate(await self._transport.request("GET", "/api/health/ready"))

    async def health(self) -> HealthStatus:
        return HealthStatus.model_validate(await self._transport.request("GET", "/api/health"))

    async def status(self) -> KnowledgeBaseStatus:
        return KnowledgeBaseStatus.model_validate(await self._transport.request("GET", "/api/status"))

    async def login(self, email: str, password: str, *, mfa_code: str | None = None) -> TokenPair:
        body: dict[str, Any] = {"email": email, "password": password}
        if mfa_code:
            body["mfa_code"] = mfa_code
        tokens = TokenPair.model_validate(await self._transport.request("POST", "/api/auth/login", json=body))
        self._transport.set_access_token(tokens.access_token)
        return tokens

    async def refresh(self, refresh_token: str) -> TokenPair:
        tokens = TokenPair.model_validate(
            await self._transport.request("POST", "/api/auth/refresh", json={"refresh_token": refresh_token})
        )
        self._transport.set_access_token(tokens.access_token)
        return tokens

    async def me(self) -> dict[str, Any]:
        return await self._transport.request("GET", "/api/auth/me")

    async def list_organizations(self) -> dict[str, Any]:
        return await self._transport.request("GET", "/api/organizations")

    async def list_projects(self, org_id: str | None = None) -> ProjectList:
        params = {"org_id": org_id or self._transport.org_id}
        return ProjectList.model_validate(await self._transport.request("GET", "/api/projects", params=params))

    async def create_project(self, project_id: str, **fields: Any) -> dict[str, Any]:
        body = {"project_id": project_id, **{k: v for k, v in fields.items() if v is not None}}
        return await self._transport.request("POST", "/api/projects", json=body)

    async def get_project(self, project_id: str) -> dict[str, Any]:
        return await self._transport.request("GET", _paths.project(project_id))

    async def apply_project(self, project_id: str) -> dict[str, Any]:
        return await self._transport.request("POST", _paths.project(project_id, "/apply"))

    async def upload(
        self,
        project_id: str,
        files: list[str | Path | tuple[str, BinaryIO | bytes]],
    ) -> IngestUploadResult:
        payload = await self._transport.request(
            "POST",
            _paths.project(project_id, "/ingest/upload"),
            files=upload_files(files),
        )
        return IngestUploadResult.model_validate(payload)

    async def start_ingest(self, project_id: str, *, idempotency_key: str | None = None, **fields: Any) -> IngestStartResult:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        payload = await self._transport.request(
            "POST",
            _paths.project(project_id, "/ingest/start"),
            json=start_ingest_payload(**fields),
            headers=headers,
        )
        return IngestStartResult.model_validate(payload)

    async def ingest_job(self, project_id: str) -> IngestJob:
        return IngestJob.model_validate(await self._transport.request("GET", _paths.project(project_id, "/ingest/job")))

    async def wait_for_ingest(self, project_id: str, *, timeout: float = 600.0, poll_interval: float = 1.0) -> IngestJob:
        try:
            async with asyncio.timeout(timeout):
                while True:
                    job = await self.ingest_job(project_id)
                    if job.is_terminal:
                        return job
                    await asyncio.sleep(poll_interval)
        except TimeoutError as exc:
            raise NexusTimeoutError(f"Ingest for {project_id} did not finish within {timeout}s") from exc

    async def ingest_and_wait(
        self,
        project_id: str,
        files: list[str | Path | tuple[str, BinaryIO | bytes]],
        **fields: Any,
    ) -> IngestJob:
        await self.upload(project_id, files)
        await self.start_ingest(project_id, **fields)
        return await self.wait_for_ingest(project_id)

    async def search(
        self,
        project_id: str,
        query: str,
        *,
        max_results: int = 5,
        query_variants: list[str] | None = None,
        filters: RetrievalFilters | dict[str, Any] | None = None,
    ) -> SearchResult:
        payload = await self._transport.request(
            "POST",
            _paths.project(project_id, "/search"),
            json=search_payload(query, max_results=max_results, query_variants=query_variants, filters=filters),
        )
        return SearchResult.model_validate(payload)

    async def search_org(
        self,
        query: str,
        *,
        org_id: str | None = None,
        max_results: int = 5,
        filters: RetrievalFilters | dict[str, Any] | None = None,
        **fields: Any,
    ) -> SearchResult:
        payload = await self._transport.request(
            "POST",
            _paths.org(self._require_org(org_id), "/search"),
            json=org_query_payload(query, max_results=max_results, filters=filters, **fields),
        )
        return SearchResult.model_validate(payload)

    async def ask(
        self,
        project_id: str,
        question: str,
        *,
        max_results: int = 5,
        filters: RetrievalFilters | dict[str, Any] | None = None,
    ) -> Answer:
        payload = await self._transport.request(
            "POST",
            _paths.project(project_id, "/generate"),
            json=generate_payload(question, max_results=max_results, filters=filters),
        )
        return Answer.model_validate(payload)

    async def ask_org(
        self,
        question: str,
        *,
        org_id: str | None = None,
        max_results: int = 5,
        filters: RetrievalFilters | dict[str, Any] | None = None,
    ) -> Answer:
        payload = await self._transport.request(
            "POST",
            _paths.org(self._require_org(org_id), "/generate"),
            json={"question": question, "max_results": max_results, **filters_payload(filters)},
        )
        return Answer.model_validate(payload)

    async def ask_stream(
        self,
        project_id: str,
        question: str,
        *,
        max_results: int = 5,
        filters: RetrievalFilters | dict[str, Any] | None = None,
    ) -> AsyncIterator[StreamEvent]:
        async for event in self._transport.stream_sse(
            "POST",
            _paths.project(project_id, "/generate/stream"),
            json=generate_payload(question, max_results=max_results, filters=filters),
        ):
            yield event

    async def create_api_key(
        self,
        *,
        org_id: str | None = None,
        label: str | None = None,
        role: str = "member",
    ) -> ApiKeyCreated:
        body = {k: v for k, v in {"label": label, "role": role}.items() if v is not None}
        payload = await self._transport.request("POST", _paths.org(self._require_org(org_id), "/api-keys"), json=body)
        return ApiKeyCreated.model_validate(payload)

    async def list_audit_events(self, *, org_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        payload = await self._transport.request(
            "GET",
            _paths.org(self._require_org(org_id), "/audit-events"),
            params={"limit": limit},
        )
        return collect_items(payload, "events")

    def _require_org(self, org_id: str | None) -> str:
        value = (org_id or self._transport.org_id or "").strip()
        if not value:
            raise ValueError("org_id is required (pass org_id=... or construct the client with org_id)")
        return value
