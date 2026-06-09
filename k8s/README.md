# Kubernetes manifests (sample)

Same logical stack as `docker-compose.yml`: chroma, redis, postgres, embed-server, rerank-server, api, mcp-gateway, ingest-worker, ui.

## Images

Build locally or pull from your registry (GitLab CI / `scripts/docker/build-all.sh`):

- `smartd-api-cpu:local` — api Deployment, mcp-gateway, and ingest-worker
- `smartd-embed-server:local` — embedding inference (port 8002)
- `smartd-rerank-server:local` — rerank inference (port 8003)
- `smartd-ui:local` — ui

With `--dual-tag-api`, `smartd-api:local` is also tagged for legacy references.

## Apply

```bash
# 1. Generate k8s/identity.secret.env (from .env or dev-safe random values)
make k8s-secret

# 2. Apply all manifests (Secret via kustomize secretGenerator + workloads)
make k8s-apply
# or: kubectl apply -k k8s/
```

`make k8s-secret` writes `k8s/identity.secret.env` (gitignored). Kustomize reads it via `secretGenerator` in `k8s/kustomization.yaml` to create the `smartd-identity` Secret. Copy `k8s/identity.secret.env.example` as a starting point if you are not using repo-root `.env`.

Identity keys consumed by pods:

| Key | postgres | smartd-api | ingest-worker | smartd-mcp |
|-----|----------|------------|-----------------|------------|
| `JWT_SECRET_KEY` | — | yes | yes | yes |
| `DATABASE_URL` | — | yes | yes | yes |
| `PGVECTOR_DSN` | — | yes | yes | yes |
| `SMARTD_API_KEYS` | — | yes | yes | yes |
| `POSTGRES_*` | yes | — | — | — |

All SmartD app pods set `PROJECT_STORE=postgres`. Postgres runs from `postgres-statefulset.yaml` with `pg_isready` probes.

Preview changes without applying:

```bash
make k8s-diff
# or: kubectl diff -k k8s/
```

Full deploy checklist (migrations + k8s when cluster available): [docs/runbooks/deploy-checklist.md](../docs/runbooks/deploy-checklist.md) and `make ops-deploy-checklist`.

## TLS ingress (production)

External traffic is terminated at `k8s/ingress.yaml` using **nginx-ingress** and **cert-manager**.

### Prerequisites

1. **Ingress controller** — install one controller and set `spec.ingressClassName: nginx`:
   - Generic Kubernetes: [ingress-nginx](https://kubernetes.github.io/ingress-nginx/deploy/)
   - Amazon EKS: [AWS Load Balancer Controller](https://kubernetes-sigs.github.io/aws-load-balancer-controller/) — use a separate Ingress manifest with `ingressClassName: alb` instead of nginx
   - Google GKE: [GKE Ingress](https://cloud.google.com/kubernetes-engine/docs/concepts/ingress) — use `ingressClassName: gce` and Google-managed certificates

2. **cert-manager** (Let's Encrypt HTTP-01):

   ```bash
   kubectl apply -f https://github.com/cert-manager/cert-manager/releases/download/v1.17.2/cert-manager.yaml
   ```

3. **DNS** — point `api.example.com` and `app.example.com` (or your hosts) at the ingress load balancer.

### Configure before apply

Edit these files for your domain and contact email:

| File | What to change |
|------|----------------|
| `k8s/ingress.yaml` | Replace `api.example.com` / `app.example.com` in `spec.tls.hosts` and `spec.rules` |
| `k8s/cert-manager-cluster-issuer.yaml` | Replace `spec.acme.email` |

Routing:

| Host | Service | Port |
|------|---------|------|
| `api.example.com` | `smartd-api` | 8000 |
| `app.example.com` | `smartd-ui` | 8080 |

The UI nginx container proxies `/api/` and `/mcp/` to backend services inside the cluster. MCP is not exposed on a separate public host.

TLS secret name: `smartd-tls` (issued by cert-manager via `letsencrypt-prod` ClusterIssuer).

### Verify

```bash
curl -I https://api.example.com/api/health/live   # expect HTTP 200 + valid cert
curl -I http://api.example.com/api/health/live    # expect 308 redirect to HTTPS
```

Security headers (X-Frame-Options, CSP, Referrer-Policy) and edge rate limiting (**1000 req/min** per IP globally) are set on `ingress.yaml`. Ingest routes have a stricter **100 req/min** limit via `ingress-api-ingest-waf.yaml`. ModSecurity OWASP CRS blocks common injection attacks at the ingress.

See [docs/security/waf-rules.md](../docs/security/waf-rules.md) for cloud WAF overlays (AWS, GCP, Cloudflare) and verification steps.

## Autoscaling (HPA)

`api-hpa.yaml` and `mcp-hpa.yaml` scale `smartd-api` (2–10 replicas) and `smartd-mcp` (1–5 replicas) on CPU (60%) and memory (70%) utilization. Requires a metrics server in the cluster (`kubectl top pods`).

```bash
kubectl get hpa
```

API pod requests are set to `500m` CPU / `2Gi` memory so HPA utilization reflects realistic idle baselines.

## Ingest worker autoscaling (KEDA)

Install KEDA once per cluster:

```bash
helm install keda kedacore/keda --namespace keda --create-namespace
```

`ingest-worker-scaledobject.yaml` scales `smartd-ingest-worker` from 0–20 replicas based on Redis list `ingest:queue` (one pod per 5 queued jobs). The Deployment declares `replicas: 0`; KEDA owns replica count.

Local compose equivalent: `docker compose up --scale ingest-worker=N`.

## BM25 sidecar storage

`bm25-configmap.yaml` sets `BM25_STORAGE_BACKEND=s3` and `BM25_BUCKET_NAME` for API and ingest-worker pods. Pair with your object store (S3, MinIO, etc.) and set `AWS_ENDPOINT_URL` / credentials via the identity Secret or pod env.

Local dev keeps `BM25_STORAGE_BACKEND=local` (filesystem under `projects/_workspace/orgs/{org}/bm25/{project}`). The RaaS overlay includes an optional **MinIO** service for S3 integration testing.

## Tenant namespaces (P3-04)

Per-tenant isolation uses `smartd-tenant-{org_id}` namespaces with tiered `ResourceQuota` and `LimitRange`. Tenant ingest workers set `TENANT_NAMESPACE` and consume org-scoped Redis queue `ingest:queue:{org_id}`.

```bash
make k8s-provision-tenant ORG_ID=acme TIER=growth
kubectl get namespaces -l smartd.io/tier
```

See [k8s/tenant/README.md](tenant/README.md) for tier limits and enterprise dedicated Chroma.

## Chroma backups (P3-05)

Daily backup CronJob at **02:00 UTC** (`chroma-backup-cronjob.yaml`) tarballs the Chroma PVC and uploads to `s3://{CHROMA_BACKUP_BUCKET}/chroma/{org_id}/{timestamp}/`.

Configure `CHROMA_BACKUP_BUCKET` and AWS credentials on the backup Job (see `chroma-backup-configmap.yaml`). Restore drill: [docs/runbooks/chroma-restore.md](../docs/runbooks/chroma-restore.md). RTO/RPO: [docs/sla.md](../docs/sla.md).

```bash
kubectl get cronjob chroma-backup
kubectl logs job -l job-name --tail=50   # after scheduled run
bash scripts/backup/backup-chroma.sh     # manual run (local or in debug pod)
```

## NetworkPolicy (P3-06)

Zero-trust pod networking via `networkpolicy.yaml` (default-deny + explicit allows). Requires a CNI that enforces NetworkPolicy (Calico, Cilium, etc.).

| Role | Egress allowed to |
|------|-------------------|
| `smartd-api` | postgres, redis, embed-server, rerank-server, chroma; external HTTPS (443) |
| `smartd-ingest-worker` | postgres, redis, embed-server, rerank-server, chroma |
| `smartd-ui` | smartd-api (8000), smartd-mcp (8081) only |
| `smartd-mcp` | postgres, redis, embed-server, rerank-server, chroma |
| All pods | DNS (kube-system:53) |
| `chroma-backup` Job | external HTTPS (443) for S3 upload |

Ingress from `ingress-nginx` namespace reaches `smartd-api` and `smartd-ui`. Platform data stores accept connections from SmartD app pods and tenant ingest workers (namespaces labeled `smartd.io/tier`). KEDA (`keda` namespace) may reach Redis for queue scaling.

Tenant provisioning applies `k8s/tenant/templates/networkpolicy.yaml.tpl` (default-deny + cross-namespace egress to platform services).

### Verify

```bash
kubectl get networkpolicy
# UI must not reach Postgres directly (expect timeout)
kubectl exec -it deploy/smartd-ui -- curl --connect-timeout 3 http://postgres:5432
# API may reach Postgres
kubectl exec -it deploy/smartd-api -- curl --connect-timeout 3 http://postgres:5432
```

If your ingress controller uses a namespace other than `ingress-nginx`, relabel that namespace or adjust the ingress allow policies in `networkpolicy.yaml`.

## WAF and DDoS (P3-07)

Edge protection via ModSecurity (OWASP CRS) on nginx-ingress plus optional cloud WAF:

| File | Purpose |
|------|---------|
| `ingress.yaml` | 1000 req/min per IP + ModSecurity on api/app hosts |
| `ingress-api-ingest-waf.yaml` | 100 req/min on `/api/projects/{id}/ingest/*` |
| `k8s/waf/*.example.*` | AWS / GCP / Cloudflare templates |

```bash
# After cluster apply + ModSecurity-enabled ingress-nginx
./scripts/security/waf-smoke-test.sh https://api.example.com
kubectl logs -n ingress-nginx -l app.kubernetes.io/component=controller --tail=50 | grep -i modsecurity
```

Full rule set and logging: [docs/security/waf-rules.md](../docs/security/waf-rules.md).

## Notes

- Ingest always uses Redis (`INGEST_QUEUE_ENABLED=1`); no in-process queue fallback.
- MCP runs in the `smartd-mcp` Deployment (port 8081), not inside the api Pod.
- Dev hot-reload is Docker-only; use `docker compose -f docker-compose.yml -f docker-compose.dev.yml up`.

See [docs/DOCKER.md](../docs/DOCKER.md).
