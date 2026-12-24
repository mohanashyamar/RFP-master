# WAF and rate limits

Ingress rate limits are defined in the Kubernetes manifests.

- Global API traffic: **1000** requests per minute per IP on `k8s/ingress.yaml`.
- Ingest routes under `/api/projects`: **100** requests per minute on `k8s/ingress-api-ingest-waf.yaml`.
- ModSecurity OWASP core rules are enabled on the ingress.

Cloud overlays, when the cluster sits behind a managed edge:

- **AWS** WAF example: `k8s/waf/aws-waf-webacl.example.json`
- GCP Cloud Armor example: `k8s/waf/gcp-cloud-armor-policy.example.yaml`
- **Cloudflare** rate-limit example: `k8s/waf/cloudflare-rate-limits.example.json`

Verify the live limits with the ingress annotations and a request that exceeds the ingest budget.
