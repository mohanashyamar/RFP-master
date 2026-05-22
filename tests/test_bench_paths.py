"""Bench playground paths must resolve under repo root, not ``src/``."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))


def test_project_root_is_repo_not_src() -> None:
    from local_rag.config import PROJECT_ROOT
    from local_rag.runtime_config.resolver import project_root

    assert project_root() == PROJECT_ROOT
    assert (project_root() / "api").is_dir()
    assert (project_root() / "src" / "local_rag").is_dir()


def test_bench_paths_under_repo_vector_db() -> None:
    from local_rag.bench.paths import bench_uploads_path, bench_vector_db_path

    assert bench_vector_db_path() == _ROOT / "vector_db" / "_bench"
    assert bench_uploads_path().parent == bench_vector_db_path()


def test_bench_catalog_lists_indexed_when_chunks_exist() -> None:
    import chromadb

    from local_rag.bench.catalog import list_bench_upload_catalog
    from local_rag.bench.paths import BENCH_COLLECTION_NAME, bench_vector_db_path

    db_path = bench_vector_db_path()
    if not db_path.exists():
        return
    client = chromadb.PersistentClient(path=str(db_path.resolve()))
    try:
        coll = client.get_collection(BENCH_COLLECTION_NAME)
    except Exception:
        return
    if coll.count() == 0:
        return
    catalog = list_bench_upload_catalog()
    assert len(catalog["files"]) >= 1
    assert any(f.get("status") == "indexed" for f in catalog["files"])
