# Kubernetes manifests (sample)

Same logical stack as `docker-compose.yml`: chroma, redis, model-server, api (supervisord: uvicorn + MCP), ingest-worker, ui.

## Images

Build locally or pull from your registry (GitLab CI / `scripts/docker/build-all.sh`):

- `smartd-api-cpu:local` — api Deployment and ingest-worker
- `smartd-model-server:local` — model-server
- `smartd-ui:local` — ui

With `--dual-tag-api`, `smartd-api:local` is also tagged for legacy references.

## Apply order

```bash
kubectl apply -f k8s/chroma-statefulset.yaml
kubectl apply -f k8s/redis-deployment.yaml
kubectl apply -f k8s/model-server-deployment.yaml
kubectl apply -f k8s/api-deployment.yaml
kubectl apply -f k8s/ingest-worker-deployment.yaml
kubectl apply -f k8s/ui-deployment.yaml
```

## Notes

- Ingest always uses Redis (`INGEST_QUEUE_ENABLED=1`); no in-process queue fallback.
- MCP listens on port 8081 inside the api Pod (same supervisord layout as Docker Compose).
- Dev hot-reload is Docker-only; use `docker compose -f docker-compose.yml -f docker-compose.dev.yml up`.

See [docs/DOCKER.md](../docs/DOCKER.md).
