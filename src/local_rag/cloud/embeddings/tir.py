"""TIR cloud embeddings."""

from __future__ import annotations

from local_rag import config
from local_rag.logger import log

RETRIEVAL_QUERY_PREFIX = (
    "Instruct: Given a web search query, retrieve relevant passages that answer the query\n"
    "Query: "
)


def embed_tir(texts: list[str], is_query: bool) -> list[list[float]]:
    import httpx
    if is_query:
        payload = {"queries": [RETRIEVAL_QUERY_PREFIX + text for text in texts]}
    else:
        payload = {"passages": texts}
    base_url = config.TIR_EMBED_URL.replace("/v1", "").rstrip("/")
    target_url = f"{base_url}/v1/models/{config.EMBEDDING_MODEL}:predict"
    resp = httpx.post(
        target_url,
        headers={
            "Authorization": f"Bearer {config.TIR_API_KEY}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=120.0,
    )
    resp.raise_for_status()
    data = resp.json().get("embeddings", {})
    if is_query:
        return data.get("query_embeddings", [])
    return data.get("passage_embeddings", [])
