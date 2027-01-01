from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def _load_drift_script():
    path = ROOT / "scripts" / "sdk" / "check_openapi_drift.py"
    spec = importlib.util.spec_from_file_location("check_openapi_drift", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_operations_catalog_lists_core_sdk_routes():
    catalog = json.loads((ROOT / "sdks" / "operations.json").read_text(encoding="utf-8"))
    paths = {(item["method"], item["path"]) for item in catalog["operations"]}
    assert ("POST", "/api/projects/{project_id}/search") in paths
    assert ("POST", "/api/projects/{project_id}/generate") in paths
    assert ("POST", "/api/projects/{project_id}/ingest/upload") in paths
    assert ("GET", "/api/health/live") in paths
    assert "filter_corpus_tags" in catalog["schemas"]["SearchRequest"]


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://127.0.0.1/openapi.json",
        "http://user:pass@127.0.0.1:8000/openapi.json",
        "not-a-url",
    ],
)
def test_drift_script_rejects_unsafe_openapi_urls(url: str):
    drift = _load_drift_script()
    with pytest.raises(ValueError):
        drift._validated_openapi_url(url)


def test_drift_script_accepts_http_openapi_url():
    drift = _load_drift_script()
    assert drift._validated_openapi_url("http://127.0.0.1:8000/openapi.json").startswith("http://")
