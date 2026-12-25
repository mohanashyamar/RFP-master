"""BM25 object storage backends (local + S3)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.index.bm25_object_storage import (
    LocalFilesystemBM25Backend,
    S3BM25StorageBackend,
    bm25_storage_backend_name,
    delete_bm25_sidecar,
    parse_org_project_from_bm25_path,
    read_bm25_sidecar,
    resolve_bm25_object_storage,
    write_bm25_sidecar,
)
from local_rag.index.bm25_store import (
    BM25_HMAC_NAME,
    BM25_JSON_NAME,
    load_bm25_payload,
    rebuild_bm25_from_collection,
)


def test_parse_org_project_from_bm25_path(tmp_path: Path) -> None:
    path = Path("projects/_workspace/orgs/acme/bm25/proposals")
    assert parse_org_project_from_bm25_path(path) == ("acme", "proposals")
    invalid_path = tmp_path / "not" / "a" / "bm25" / "layout"
    invalid_path.mkdir(parents=True)
    assert parse_org_project_from_bm25_path(invalid_path) is None


def test_local_backend_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    backend = LocalFilesystemBM25Backend()
    payload = b'{"version": 2}'
    backend.write("org-a", "proj-b", BM25_JSON_NAME, payload)
    assert backend.read("org-a", "proj-b", BM25_JSON_NAME) == payload
    backend.delete("org-a", "proj-b", BM25_JSON_NAME)
    assert backend.read("org-a", "proj-b", BM25_JSON_NAME) is None


def test_write_and_read_sidecar_local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BM25_STORAGE_BACKEND", "local")
    db_path = tmp_path / "projects" / "_workspace" / "orgs" / "org-a" / "bm25" / "proj-b"
    db_path.mkdir(parents=True)
    write_bm25_sidecar(db_path, json_text='{"tokenized": []}', hmac_text="abc")
    sidecar = read_bm25_sidecar(db_path)
    assert sidecar == ('{"tokenized": []}', "abc")


def test_s3_backend_read_write_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BM25_STORAGE_BACKEND", "s3")
    monkeypatch.setenv("BM25_BUCKET_NAME", "smartd-bm25")
    monkeypatch.setenv("BM25_PREFIX", "bm25/")
    store: dict[str, bytes] = {}
    client = MagicMock()
    client.exceptions.NoSuchKey = type("NoSuchKey", (Exception,), {})

    def put_object(**kwargs) -> None:
        store[kwargs["Key"]] = kwargs["Body"]

    def get_object(**kwargs) -> dict:
        key = kwargs["Key"]
        if key not in store:
            raise client.exceptions.NoSuchKey({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": MagicMock(read=lambda: store[key])}

    def delete_object(**kwargs) -> None:
        store.pop(kwargs["Key"], None)

    client.put_object = put_object
    client.get_object = get_object
    client.delete_object = delete_object

    with patch.object(S3BM25StorageBackend, "_client", return_value=client, autospec=True):
        backend = S3BM25StorageBackend(bucket="smartd-bm25", prefix="bm25/")
        backend.write("org-x", "proj-y", BM25_JSON_NAME, b"{}")
        backend.write("org-x", "proj-y", BM25_HMAC_NAME, b"sig")
        assert backend.read("org-x", "proj-y", BM25_JSON_NAME) == b"{}"
        backend.delete("org-x", "proj-y", BM25_JSON_NAME)
        assert backend.read("org-x", "proj-y", BM25_JSON_NAME) is None


def test_rebuild_persists_to_s3_when_configured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BM25_STORAGE_BACKEND", "s3")
    monkeypatch.setenv("BM25_BUCKET_NAME", "smartd-bm25")
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    db_path = tmp_path / "projects" / "_workspace" / "orgs" / "org-a" / "bm25" / "proj-b"
    store: dict[str, bytes] = {}
    client = MagicMock()
    client.put_object = lambda **kwargs: store.update({kwargs["Key"]: kwargs["Body"]})
    client.get_object = MagicMock(
        side_effect=lambda **kwargs: {"Body": MagicMock(read=lambda: store[kwargs["Key"]])},
    )
    client.delete_object = MagicMock()

    collection = MagicMock()
    collection.get.return_value = {
        "documents": ["hello world"],
        "metadatas": [{}],
        "ids": ["id-1"],
    }
    with patch.object(S3BM25StorageBackend, "_client", return_value=client, autospec=True), patch(
        "local_rag.index.bm25_store.decrypt_documents_batch",
        return_value=["hello world"],
        autospec=True,
    ), patch(
        "local_rag.index.bm25_store.is_db_encryption_enabled",
        return_value=False,
        autospec=True,
    ), patch(
        "local_rag.index.bm25_store.prepare_storage_batch",
        return_value=(["hello world"], [{}]),
        autospec=True,
    ), patch(
        "local_rag.index.bm25_store.tokenize_for_bm25",
        return_value=["hello", "world"],
        autospec=True,
    ):
        rebuild_bm25_from_collection(collection, db_path=db_path)
    assert any(key.endswith(f"org-a/proj-b/{BM25_JSON_NAME}") for key in store)


def test_load_bm25_payload_reads_from_s3(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BM25_STORAGE_BACKEND", "s3")
    monkeypatch.setenv("BM25_BUCKET_NAME", "smartd-bm25")
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    db_path = tmp_path / "projects" / "_workspace" / "orgs" / "org-a" / "bm25" / "proj-b"
    payload = {
        "version": 2,
        "ids": ["id-1"],
        "documents": ["hello"],
        "metadatas": [{}],
        "tokenized": [["hello"]],
    }
    json_text = json.dumps(payload)
    from local_rag.index.bm25_store import _sign_bytes

    hmac_text = _sign_bytes(json_text.encode("utf-8"))
    store = {
        "bm25/org-a/proj-b/bm25_corpus.json": json_text.encode("utf-8"),
        "bm25/org-a/proj-b/bm25_index.hmac": hmac_text.encode("utf-8"),
    }
    client = MagicMock()
    client.get_object = MagicMock(
        side_effect=lambda **kwargs: {"Body": MagicMock(read=lambda: store[kwargs["Key"]])},
    )
    with patch.object(S3BM25StorageBackend, "_client", return_value=client, autospec=True):
        loaded = load_bm25_payload(db_path)
    assert loaded is not None
    assert loaded["ids"] == ["id-1"]


def test_delete_bm25_sidecar_clears_s3_and_local(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BM25_STORAGE_BACKEND", "s3")
    monkeypatch.setenv("BM25_BUCKET_NAME", "smartd-bm25")
    db_path = tmp_path / "projects" / "_workspace" / "orgs" / "org-a" / "bm25" / "proj-b"
    db_path.mkdir(parents=True)
    (db_path / BM25_JSON_NAME).write_text("{}", encoding="utf-8")
    store = {"bm25/org-a/proj-b/bm25_corpus.json": b"{}"}
    client = MagicMock()
    client.delete_object = MagicMock(side_effect=lambda **kwargs: store.pop(kwargs["Key"], None))
    with patch.object(S3BM25StorageBackend, "_client", return_value=client, autospec=True):
        delete_bm25_sidecar(db_path)
    assert not (db_path / BM25_JSON_NAME).is_file()
    client.delete_object.assert_called()


def test_resolve_backend_defaults_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BM25_STORAGE_BACKEND", raising=False)
    assert bm25_storage_backend_name() == "local"
    assert isinstance(resolve_bm25_object_storage(), LocalFilesystemBM25Backend)
