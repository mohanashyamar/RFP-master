# Model registry (source of truth)

Deployment **must not** treat `.env` templates as the canonical model list.  
Use [`env/compose.defaults.env`](../env/compose.defaults.env) + `scripts/sync_env.py` for stack keys; model IDs come from JSON + `.env.local` (preflight).  
Configure models from these JSON files:

| File | Purpose |
|------|---------|
| [`catalog.json`](catalog.json) | Product models: id, dimensions, chunking, **`server`** (container id) |
| [`servers.json`](servers.json) | Inference containers: **`url_env`**, **`default_url`**, `/capabilities` |
| [`search_stacks.json`](search_stacks.json) | Named presets + **`default_stack_id`** for default embed/rerank |

## Add a model

1. Add a row to `catalog.json` with `"server": "<id from servers.json>"`.
2. Ensure weights exist on that container (`models/local/<safe-id>/` or HF cache on first `/embed`).

## Add a container

1. Add a row to `servers.json` (`id`, `url_env`, `default_url`).
2. Add a compose service and set `url_env` in the deployment environment.
3. Set `SERVER_ID` on the embed/rerank (or Jina) image to match `id`.

Default stack uses **`embed-server`** (port 8002) for embeddings and **`rerank-server`** (port 8003) for reranking. Optional Jina combined server remains under profile `model-jina`.

## Local dev

`scripts/dev_stack_preflight.py` writes `MODEL_SERVER_*_URL` and default `EMBEDDING_MODEL` / `RERANKER_MODEL` into `.env.local` from this registry.
