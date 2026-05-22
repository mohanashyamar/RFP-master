# Local HuggingFace models

SmartD loads embedding and rerank models from this folder at runtime (no Hub access required when files are present).

## Default models

| Model | Role |
|-------|------|
| `BAAI/bge-small-en-v1.5` | Embedding (384-dim) |
| `BAAI/bge-reranker-base` | Cross-encoder reranker |

## Download

While online, use the API or CLI:

```bash
curl -X POST http://localhost:8000/api/models/download -H "Content-Type: application/json" -d "{\"model_id\": \"BAAI/bge-small-en-v1.5\"}"
```

Or set `SMARTD_AUTO_DOWNLOAD_MODELS=1` before startup to download missing local models automatically.

Each model is stored under `models/local/<safe-model-id>/`.
