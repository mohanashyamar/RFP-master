"""Real-stack integration tests for OpenAI-compatible /v1/* API and /widget/rag-widget.js.

Exercises api.main.app directly through FastAPI TestClient using real auth,
real org isolation, real workspace/project manifests, and real SSE framing.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.loader import clear_workspace_cache, save_workspace
from local_rag.workspace.schema import (
    NODE_COLLECTION,
    NODE_DIVISION,
    NODE_ORGANIZATION,
    NODE_TEAM,
    OrganizationRecord,
    StructureNode,
    WorkspaceManifest,
)


@pytest.fixture
def isolated_multi_org_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[dict[str, Any]]:
    """Create a real two-org workspace on disk with scoped API keys."""
    monkeypatch.setenv("PROJECT_STORE", "file")
    monkeypatch.setenv("LOCAL_RAG_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")

    from local_rag.runtime_config import paths as rc_paths

    monkeypatch.setattr(rc_paths, "active_project_root", lambda: tmp_path)
    workspace_dir = tmp_path / "projects" / "_workspace"
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: workspace_dir)
    clear_workspace_cache()

    org_a = "org-alpha"
    org_b = "org-beta"
    proj_a = "alpha-kb"
    proj_b = "beta-kb"

    ws = WorkspaceManifest(
        organizations=[
            OrganizationRecord(id=org_a, display_name="Org Alpha"),
            OrganizationRecord(id=org_b, display_name="Org Beta"),
        ],
        nodes=[
            StructureNode(id="node-org-a", display_name="Org Alpha", type=NODE_ORGANIZATION, org_id=org_a),
            StructureNode(id="node-div-a", display_name="Div Alpha", type=NODE_DIVISION, parent_id="node-org-a", org_id=org_a),
            StructureNode(id="node-team-a", display_name="Team Alpha", type=NODE_TEAM, parent_id="node-div-a", org_id=org_a),
            StructureNode(
                id="node-col-a",
                display_name="Alpha KB",
                type=NODE_COLLECTION,
                parent_id="node-team-a",
                org_id=org_a,
                project_id=proj_a,
            ),
            StructureNode(id="node-org-b", display_name="Org Beta", type=NODE_ORGANIZATION, org_id=org_b),
            StructureNode(id="node-div-b", display_name="Div Beta", type=NODE_DIVISION, parent_id="node-org-b", org_id=org_b),
            StructureNode(id="node-team-b", display_name="Team Beta", type=NODE_TEAM, parent_id="node-div-b", org_id=org_b),
            StructureNode(
                id="node-col-b",
                display_name="Beta KB",
                type=NODE_COLLECTION,
                parent_id="node-team-b",
                org_id=org_b,
                project_id=proj_b,
            ),
        ],
    )
    save_workspace(ws)
    save_manifest(new_project_manifest(proj_a, display_name="Alpha Knowledge Base"))
    save_manifest(new_project_manifest(proj_b, display_name="Beta Knowledge Base"))

    key_a = "sk-rag-alpha-secret-0001"
    key_b = "sk-rag-beta-secret-0002"
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({key_a: [org_a], key_b: [org_b]}),
    )

    try:
        yield {
            "org_a": org_a,
            "org_b": org_b,
            "proj_a": proj_a,
            "proj_b": proj_b,
            "key_a": key_a,
            "key_b": key_b,
        }
    finally:
        clear_workspace_cache()


def test_v1_models_rejects_unauthenticated_with_openai_error_envelope(
    real_api_client: TestClient,
) -> None:
    resp = real_api_client.get("/v1/models")
    assert resp.status_code == 401
    body = resp.json()
    assert "error" in body
    assert body["error"]["type"] == "authentication_error"
    assert body["error"]["code"] in {"missing_api_key", "invalid_api_key"}


def test_v1_models_enforces_cross_org_isolation(
    real_api_client: TestClient,
    isolated_multi_org_env: dict[str, Any],
) -> None:
    resp_a = real_api_client.get(
        "/v1/models",
        headers={"Authorization": f"Bearer {isolated_multi_org_env['key_a']}"},
    )
    assert resp_a.status_code == 200
    body_a = resp_a.json()
    assert body_a["object"] == "list"
    ids_a = [m["id"] for m in body_a["data"]]
    assert ids_a == [f"rag:{isolated_multi_org_env['proj_a']}"]
    assert body_a["data"][0]["owned_by"] == isolated_multi_org_env["org_a"]

    resp_b = real_api_client.get(
        "/v1/models",
        headers={"X-API-Key": isolated_multi_org_env["key_b"]},
    )
    assert resp_b.status_code == 200
    ids_b = [m["id"] for m in resp_b.json()["data"]]
    assert ids_b == [f"rag:{isolated_multi_org_env['proj_b']}"]
    assert f"rag:{isolated_multi_org_env['proj_a']}" not in ids_b


def test_v1_chat_completions_non_streaming_contract(
    real_api_client: TestClient,
    isolated_multi_org_env: dict[str, Any],
) -> None:
    resp = real_api_client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {isolated_multi_org_env['key_a']}"},
        json={
            "model": f"rag:{isolated_multi_org_env['proj_a']}",
            "messages": [
                {"role": "system", "content": "Be concise."},
                {"role": "user", "content": "What is our encryption standard?"},
            ],
            "stream": False,
            "rag_options": {"top_k": 3, "include_citations": True},
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"].startswith("chatcmpl-")
    assert body["object"] == "chat.completion"
    assert isinstance(body["created"], int)
    assert body["model"] == f"rag:{isolated_multi_org_env['proj_a']}"
    assert len(body["choices"]) == 1
    assert body["choices"][0]["index"] == 0
    assert body["choices"][0]["message"]["role"] == "assistant"
    assert isinstance(body["choices"][0]["message"]["content"], str)
    assert len(body["choices"][0]["message"]["content"]) > 0
    assert body["choices"][0]["finish_reason"] == "stop"
    assert body["usage"]["prompt_tokens"] >= 1
    assert body["usage"]["completion_tokens"] >= 1
    assert body["usage"]["total_tokens"] == (
        body["usage"]["prompt_tokens"] + body["usage"]["completion_tokens"]
    )
    assert isinstance(body["citations"], list)


def test_v1_chat_completions_streaming_sse_contract(
    real_api_client: TestClient,
    isolated_multi_org_env: dict[str, Any],
) -> None:
    resp = real_api_client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {isolated_multi_org_env['key_a']}"},
        json={
            "model": "default",
            "messages": [{"role": "user", "content": "Summarize the onboarding policy."}],
            "stream": True,
        },
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers.get("content-type", "")
    assert resp.headers.get("cache-control") == "no-cache"

    raw_frames = [line for line in resp.text.splitlines() if line.startswith("data: ")]
    assert len(raw_frames) >= 3
    assert raw_frames[-1] == "data: [DONE]"

    json_frames = [json.loads(line[len("data: ") :]) for line in raw_frames[:-1]]
    assert all(frame["object"] == "chat.completion.chunk" for frame in json_frames)
    assert json_frames[0]["choices"][0]["delta"].get("role") == "assistant"
    assert json_frames[-1]["choices"][0]["finish_reason"] == "stop"
    assert "citations" in json_frames[-1]
    assert "usage" in json_frames[-1]

    streamed_text = "".join(
        frame["choices"][0]["delta"].get("content", "")
        for frame in json_frames
    )
    assert len(streamed_text.strip()) > 0


def test_v1_chat_completions_cross_org_and_unknown_model_return_404(
    real_api_client: TestClient,
    isolated_multi_org_env: dict[str, Any],
) -> None:
    cross_resp = real_api_client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {isolated_multi_org_env['key_a']}"},
        json={
            "model": f"rag:{isolated_multi_org_env['proj_b']}",
            "messages": [{"role": "user", "content": "Leak beta docs"}],
        },
    )
    assert cross_resp.status_code == 404
    cross_body = cross_resp.json()
    assert cross_body["error"]["code"] == "model_not_found"
    assert cross_body["error"]["param"] == "model"

    unknown_resp = real_api_client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {isolated_multi_org_env['key_a']}"},
        json={
            "model": "rag:does-not-exist",
            "messages": [{"role": "user", "content": "Hello"}],
        },
    )
    assert unknown_resp.status_code == 404
    assert unknown_resp.json()["error"]["code"] == "model_not_found"


def test_v1_chat_completions_invalid_payload_returns_400_or_422(
    real_api_client: TestClient,
    isolated_multi_org_env: dict[str, Any],
) -> None:
    missing_fields = real_api_client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {isolated_multi_org_env['key_a']}"},
        json={"model": f"rag:{isolated_multi_org_env['proj_a']}", "messages": []},
    )
    assert missing_fields.status_code in {400, 422}

    no_user_msg = real_api_client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {isolated_multi_org_env['key_a']}"},
        json={
            "model": f"rag:{isolated_multi_org_env['proj_a']}",
            "messages": [{"role": "system", "content": "Only system"}],
        },
    )
    assert no_user_msg.status_code == 400
    assert no_user_msg.json()["error"]["param"] == "messages"


def test_widget_script_route_serves_shadow_dom_xss_safe_bundle(
    real_api_client: TestClient,
) -> None:
    resp = real_api_client.get("/widget/rag-widget.js")
    assert resp.status_code == 200
    assert "javascript" in resp.headers.get("content-type", "").lower()
    assert resp.headers.get("x-content-type-options") == "nosniff"
    body = resp.text
    assert "attachShadow" in body
    assert "RagStudioWidget" in body
    assert "innerHTML" not in body
    assert "outerHTML" not in body
    assert "insertAdjacentHTML" not in body
