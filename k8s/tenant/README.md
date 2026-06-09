# Tenant namespace provisioning (P3-04)

Per-tenant Kubernetes namespaces isolate ingest worker (and optional dedicated Chroma) resource usage via `ResourceQuota` and `LimitRange`.

## Quick start

```bash
# Platform stack must exist first (default namespace)
make k8s-apply

# Provision tenant worker namespace
make k8s-provision-tenant ORG_ID=acme TIER=growth
```

Windows (PowerShell):

```powershell
$env:ORG_ID = "acme"; $env:TIER = "growth"
powershell -File scripts/k8s/provision-tenant.ps1
```

## Tiers

| Tier | requests.cpu | requests.memory | limits.cpu | limits.memory | pods |
|------|--------------|-----------------|------------|---------------|------|
| starter | 2 | 4Gi | 4 | 8Gi | 10 |
| growth | 4 | 8Gi | 8 | 16Gi | 20 |
| enterprise | 8 | 16Gi | 16 | 32Gi | 40 |

Enterprise provisioning also deploys a dedicated Chroma StatefulSet in the tenant namespace (`TENANT_NAMESPACE` env set on the pod).

## What gets created

Namespace `smartd-tenant-{org_id}` (sanitized slug) with labels:

- `smartd.io/org-id`
- `smartd.io/tier`

Resources applied:

1. `ResourceQuota` (`tenant-quota`)
2. `LimitRange` (`tenant-limit-range`) — rejects pods without resource requests
3. NetworkPolicy default-deny + tenant ingest-worker egress to platform services (P3-06)
4. Copy of `smartd-identity` Secret from the platform namespace
5. Tenant-scoped `smartd-ingest-worker` Deployment + KEDA `ScaledObject` on `ingest:queue:{org_id}`

Shared platform services (Postgres, Redis, embed/rerank servers) remain in the platform namespace; tenant workers reach them via cluster DNS (`*.svc.cluster.local`).

## Verify

```bash
kubectl get namespaces -l smartd.io/tier
kubectl describe resourcequota tenant-quota -n smartd-tenant-acme
kubectl get pods -n smartd-tenant-acme
```

When quota is exhausted, new pods stay `Pending` with a quota exceeded event; other tenant namespaces are unaffected.
