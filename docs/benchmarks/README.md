# Retrieval benchmark

Reproducible retrieval quality and indexing-cost measurements for Nexus RAG Platform.
Numbers below were produced by `python -m local_rag.bench run` on the recorded commit.

## Reproduction

```bash
python -m local_rag.bench fetch-dataset
python -m local_rag.bench fetch-models --allow-download   # manual opt-in; never automatic
python -m local_rag.bench run --dataset scifact --offline --max-docs 650 --max-queries 50
python -m local_rag.bench gate
```

The stack stays offline unless you opt in: `HF_HUB_OFFLINE=1` and `ALLOW_MODEL_AUTO_DOWNLOAD=false`.
Missing weights fail with a clear error instead of downloading.

## Environment

- Commit: `7141228ecb8463acbf72f8d10fc9c663e30c9521`
- Seed: `13`
- Python: `3.12.3`
- Platform: `Linux-6.12.120+-x86_64-with-glibc2.39`
- CPU: `Intel(R) Xeon(R) Processor` (4 vCPU)
- RAM: `15.63 GiB`
- Embedding model: `BAAI/bge-m3`
- Reranker: `BAAI/bge-reranker-base`
- Vector backend: `chroma`

## Dataset

- Name: **scifact** (test split)
- Documents: 650
- Queries: 50
- License: claims CC BY 4.0; abstracts ODC-By 1.0 (Semantic Scholar S2ORC, as distributed with SciFact)
- Upstream: https://github.com/allenai/scifact/blob/master/LICENSE.md

SciFact is downloaded at run time and is not redistributed in this repository.

## Results

| Mode | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| bm25 | 0.8900 | 0.9100 | 0.8125 | 0.8318 | 5.1 | 6.8 |
| dense | 0.9100 | 0.9100 | 0.8483 | 0.8569 | 145.8 | 173.6 |
| hybrid | 0.9400 | 0.9600 | 0.8815 | 0.8962 | 163.4 | 238.2 |
| hybrid_rerank | 0.9600 | 0.9600 | 0.9057 | 0.9173 | 4048.3 | 5309.9 |

Modes:

- `bm25`: framework BM25 sidecar only (`rank-bm25`, not Anserini/Lucene).
- `dense`: Chroma dense retrieval with `BAAI/bge-m3`.
- `hybrid`: dense + BM25 fused with weighted RRF.
- `hybrid_rerank`: hybrid candidates reranked with `BAAI/bge-reranker-base`.

Adaptive query routing, multi-hop, rescue, and query cache were turned off so the ranking metrics stay comparable across modes. Query variant mode was `minimal`.

## Indexing cost (estimated)

- Chunks indexed: 656
- Ingest wall time: 500.0 s
- Index storage: 0.0285 GiB
- Compute USD / 1M chunks: 35.57
- Storage USD / 1M chunks-month: 3.48
- First-month total USD / 1M chunks: 39.04

Compute uses measured ingest wall time × host vCPU count × $0.042/vCPU-hour. Storage uses measured index bytes × $0.08/GB-month. Rates are planning assumptions, not a cloud invoice. Query-time embedding cost is excluded from this indexing figure.

## Published reference numbers (not run here)

Hosted competitors (Glean, Vectara, Bedrock Knowledge Bases, Azure AI Search) were not run.
The figures below are published BEIR SciFact nDCG@10 scores for context only.

| System | SciFact nDCG@10 | Source |
|---|---:|---|
| BM25 (Anserini) | 0.665 | [Thakur et al., BEIR 2021, Table 2](https://arxiv.org/abs/2104.08663) |
| TAS-B | 0.643 | same |
| ColBERT | 0.671 | same |
| BM25+CE | 0.688 | same |
| BM25 | 0.665 | [Kamalloo et al., BEIR resources 2023, Table 2](https://arxiv.org/abs/2306.07471) |
| Contriever | 0.677 | same |

These published systems use different tokenizers, BM25 implementations, and evaluation harnesses.
They are labeled citations, not measurements from this repository.

## Limitations

- Default SciFact run uses a seed-13 subset of 650 documents and 50 queries; gold documents for the selected queries are retained. Pass --full for the complete 5,183-document corpus and all 300 test queries.
- The harness binds a platform-admin principal because SciFact has no document ACL; otherwise the API path overfetches candidates for a missing principal.
- SciFact abstracts are short; most documents become a single chunk.
- Framework BM25 uses rank-bm25, so scores are not identical to Anserini BM25.
- Latency is measured on this host after a short warmup and includes HTTP embedding.
- Cost figures use stated planning rates, not a cloud bill.
- Faithfulness stays off unless --faithfulness is set and an LLM provider is configured.
