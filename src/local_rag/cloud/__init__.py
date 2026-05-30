"""LLM provider gate — see ``local_rag.cloud.gate``.

Cloud retrieval providers (TIR, Gemini embed/rerank, Jina) have been removed.
The retrieval stack is always local (model-server-bge or on-device SentenceTransformer).
"""
