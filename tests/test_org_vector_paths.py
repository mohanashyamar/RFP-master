"""Org vector path and collection naming."""

from __future__ import annotations

import pytest

from local_rag.org.isolation import OrgIsolationError
from local_rag.org.storage import (
    org_vector_db_path,
    org_vector_db_path_relative,
    project_bm25_path_relative,
    project_collection_name,
    validate_org_id_segment,
)


def test_org_vector_db_path_relative() -> None:
    assert org_vector_db_path_relative("akamai") == "projects/_workspace/orgs/akamai/vector_db"


def test_project_bm25_path_relative() -> None:
    assert (
        project_bm25_path_relative("akamai", "contracts")
        == "projects/_workspace/orgs/akamai/bm25/contracts"
    )


def test_validate_org_id_segment_accepts_safe_ids() -> None:
    validate_org_id_segment("org-a_1")


def test_project_collection_name_default() -> None:
    assert project_collection_name("my-project") == "my_project_kb"
