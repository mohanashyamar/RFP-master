from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_operations_catalog_lists_core_sdk_routes():
    catalog = json.loads((ROOT / "sdks" / "operations.json").read_text(encoding="utf-8"))
    paths = {(item["method"], item["path"]) for item in catalog["operations"]}
    assert ("POST", "/api/projects/{project_id}/search") in paths
    assert ("POST", "/api/projects/{project_id}/generate") in paths
    assert ("POST", "/api/projects/{project_id}/ingest/upload") in paths
    assert ("GET", "/api/health/live") in paths
    assert "filter_corpus_tags" in catalog["schemas"]["SearchRequest"]
