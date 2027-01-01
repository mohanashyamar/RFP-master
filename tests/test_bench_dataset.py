"""Dataset loader tests for BEIR layout and the committed gate fixture."""

from __future__ import annotations

import json
from pathlib import Path

from local_rag.bench.dataset import (
    doc_id_from_source,
    load_beir_dir,
    load_gate_fixture,
    load_qrels,
    subset_dataset,
    write_corpus_files,
)


def _write_mini_beir(root: Path) -> None:
    (root / "qrels").mkdir(parents=True)
    (root / "corpus.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"_id": "10", "title": "Alpha", "text": "alpha body"}),
                json.dumps({"_id": "20", "title": "Beta", "text": "beta body"}),
                json.dumps({"_id": "30", "title": "Gamma", "text": "gamma body"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "queries.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"_id": "q1", "text": "alpha query"}),
                json.dumps({"_id": "q2", "text": "unused query"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "qrels" / "test.tsv").write_text(
        "query-id\tcorpus-id\tscore\nq1\t10\t1\nq1\t20\t1\n",
        encoding="utf-8",
    )


def test_load_beir_dir_filters_to_judged_queries(tmp_path: Path) -> None:
    _write_mini_beir(tmp_path)
    dataset = load_beir_dir(tmp_path, name="mini", split="test")
    assert dataset.doc_count == 3
    assert dataset.query_count == 1
    assert dataset.queries["q1"] == "alpha query"
    assert dataset.qrels["q1"]["10"] == 1.0
    assert "q2" not in dataset.queries


def test_load_qrels_skips_header(tmp_path: Path) -> None:
    path = tmp_path / "qrels.tsv"
    path.write_text("query-id\tcorpus-id\tscore\nq9\td1\t2\n", encoding="utf-8")
    qrels = load_qrels(path)
    assert qrels["q9"]["d1"] == 2.0


def test_write_corpus_files_and_source_roundtrip(tmp_path: Path) -> None:
    _write_mini_beir(tmp_path)
    dataset = load_beir_dir(tmp_path, name="mini")
    files = write_corpus_files(dataset, tmp_path / "out")
    assert len(files) == 3
    text = (tmp_path / "out" / "10.txt").read_text(encoding="utf-8")
    assert "Alpha" in text
    assert "alpha body" in text
    assert doc_id_from_source("projects/x/10.txt") == "10"


def test_subset_keeps_gold_docs(tmp_path: Path) -> None:
    _write_mini_beir(tmp_path)
    dataset = load_beir_dir(tmp_path, name="mini")
    subset = subset_dataset(dataset, max_docs=2, max_queries=1, seed=13)
    assert "10" in subset.corpus
    assert "20" in subset.corpus
    assert subset.query_count == 1


def test_subset_query_sample_is_deterministic(tmp_path: Path) -> None:
    _write_mini_beir(tmp_path)
    (tmp_path / "queries.jsonl").write_text(
        "\n".join(json.dumps({"_id": f"q{i}", "text": f"query {i}"}) for i in range(1, 6)) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "qrels" / "test.tsv").write_text(
        "query-id\tcorpus-id\tscore\n" + "\n".join(f"q{i}\t10\t1" for i in range(1, 6)) + "\n",
        encoding="utf-8",
    )
    dataset = load_beir_dir(tmp_path, name="mini")
    first = subset_dataset(dataset, max_queries=2, seed=13)
    second = subset_dataset(dataset, max_queries=2, seed=13)
    assert first.query_count == 2
    assert list(first.queries) == list(second.queries)


def test_gate_fixture_loads() -> None:
    dataset = load_gate_fixture()
    assert dataset.name == "gate-fixture"
    assert dataset.doc_count == 12
    assert dataset.query_count == 8
    assert dataset.qrels["q1"]["d1"] == 1.0
