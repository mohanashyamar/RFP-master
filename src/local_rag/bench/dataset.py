"""Load BEIR-format retrieval datasets and the committed CI gate fixture."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


SCIFACT_LICENSE = {
    "dataset": "BEIR SciFact (Wadden et al., 2020; Thakur et al., 2021)",
    "claims": "CC BY 4.0",
    "abstracts": "ODC-By 1.0 (Semantic Scholar S2ORC, as distributed with SciFact)",
    "beir_release": "https://github.com/beir-cellar/beir",
    "upstream_license": "https://github.com/allenai/scifact/blob/master/LICENSE.md",
    "download": "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip",
    "md5": "5f7d1de60b170fc8027bb7898e2efca1",
}


@dataclass
class RetrievalDataset:
    name: str
    corpus: dict[str, dict[str, str]]
    queries: dict[str, str]
    qrels: dict[str, dict[str, float]]
    license: dict[str, str] = field(default_factory=dict)
    split: str = "test"

    @property
    def doc_count(self) -> int:
        return len(self.corpus)

    @property
    def query_count(self) -> int:
        return len(self.queries)


BENCH_DIR_NAME = ".bench"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def default_cache_dir() -> Path:
    return repo_root() / BENCH_DIR_NAME / "datasets"


def gate_fixture_dir() -> Path:
    return repo_root() / "eval" / "bench" / "gate"


def _read_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text:
            rows.append(json.loads(text))
    return rows


def load_qrels(path: Path) -> dict[str, dict[str, float]]:
    qrels: dict[str, dict[str, float]] = {}
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        return qrels
    start = 1 if lines[0].lower().startswith("query-id") or "\t" in lines[0] and not lines[0][0].isdigit() else 0
    header = lines[0].lower()
    if "query-id" in header or header.startswith("qid"):
        start = 1
    for line in lines[start:]:
        parts = line.strip().split("\t")
        if len(parts) < 3:
            parts = line.strip().split()
        if len(parts) < 3:
            continue
        qid, doc_id, score = parts[0], parts[1], parts[2]
        qrels.setdefault(qid, {})[doc_id] = float(score)
    return qrels


def load_beir_dir(root: Path, *, name: str, split: str = "test") -> RetrievalDataset:
    corpus_path = root / "corpus.jsonl"
    queries_path = root / "queries.jsonl"
    qrels_path = root / "qrels" / f"{split}.tsv"
    if not corpus_path.is_file() or not queries_path.is_file() or not qrels_path.is_file():
        raise FileNotFoundError(
            f"BEIR dataset incomplete under {root}. Expected corpus.jsonl, queries.jsonl, qrels/{split}.tsv."
        )
    corpus: dict[str, dict[str, str]] = {}
    for row in _read_jsonl(corpus_path):
        doc_id = str(row.get("_id") or row.get("id") or "").strip()
        if not doc_id:
            continue
        corpus[doc_id] = {
            "title": str(row.get("title") or ""),
            "text": str(row.get("text") or ""),
        }
    queries: dict[str, str] = {}
    for row in _read_jsonl(queries_path):
        qid = str(row.get("_id") or row.get("id") or "").strip()
        text = str(row.get("text") or row.get("title") or "").strip()
        if qid and text:
            queries[qid] = text
    qrels = load_qrels(qrels_path)
    judged = {qid: queries[qid] for qid in qrels if qid in queries}
    license_info = dict(SCIFACT_LICENSE) if name == "scifact" else {"dataset": name}
    return RetrievalDataset(
        name=name,
        corpus=corpus,
        queries=judged,
        qrels={qid: qrels[qid] for qid in judged},
        license=license_info,
        split=split,
    )


def load_gate_fixture(root: Path | None = None) -> RetrievalDataset:
    fixture = root or gate_fixture_dir()
    return load_beir_dir(fixture, name="gate-fixture", split="test")


def subset_dataset(
    dataset: RetrievalDataset,
    *,
    max_docs: int | None = None,
    max_queries: int | None = None,
    seed: int = 13,
) -> RetrievalDataset:
    """Keep judged queries and a deterministic corpus slice that still contains their gold docs."""
    query_ids = sorted(dataset.queries)
    if max_queries is not None:
        import random

        rng = random.Random(seed)
        shuffled = list(query_ids)
        rng.shuffle(shuffled)
        query_ids = sorted(shuffled[: max(0, max_queries)])
    qrels = {qid: dict(dataset.qrels[qid]) for qid in query_ids}
    required = {doc_id for rels in qrels.values() for doc_id, score in rels.items() if score > 0}
    corpus_ids = list(dataset.corpus)
    if max_docs is not None and max_docs < len(corpus_ids):
        rng_ids = sorted(corpus_ids)
        # Deterministic shuffle without importing random globally in metric tests.
        import random

        rng = random.Random(seed)
        rng.shuffle(rng_ids)
        keep = set(required)
        for doc_id in rng_ids:
            if len(keep) >= max_docs:
                break
            keep.add(doc_id)
        if len(keep) > max_docs:
            extra = [doc_id for doc_id in keep if doc_id not in required]
            keep = set(required) | set(extra[: max(0, max_docs - len(required))])
        corpus = {doc_id: dataset.corpus[doc_id] for doc_id in keep if doc_id in dataset.corpus}
        qrels = {
            qid: {doc_id: score for doc_id, score in rels.items() if doc_id in corpus}
            for qid, rels in qrels.items()
        }
        qrels = {qid: rels for qid, rels in qrels.items() if any(score > 0 for score in rels.values())}
        query_ids = [qid for qid in query_ids if qid in qrels]
    else:
        corpus = dict(dataset.corpus)
    return RetrievalDataset(
        name=dataset.name,
        corpus=corpus,
        queries={qid: dataset.queries[qid] for qid in query_ids},
        qrels=qrels,
        license=dict(dataset.license),
        split=dataset.split,
    )


def write_corpus_files(dataset: RetrievalDataset, dest: Path) -> list[Path]:
    """Write one UTF-8 text file per document so ingest can recover the BEIR id from the filename."""
    dest.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for doc_id, row in dataset.corpus.items():
        safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in doc_id)
        path = dest / f"{safe}.txt"
        title = (row.get("title") or "").strip()
        text = (row.get("text") or "").strip()
        body = f"{title}\n\n{text}".strip() + "\n"
        path.write_text(body, encoding="utf-8")
        paths.append(path)
    return paths


def doc_id_from_source(source: str) -> str:
    name = Path(str(source).replace("\\", "/")).name
    if name.lower().endswith(".txt"):
        name = name[:-4]
    return name
