# SmartD — Docker Compose shortcuts
#
# Requires GNU make (Linux/macOS) or Git Bash / WSL on Windows.
# Without make: copy the docker compose line from the target and run it directly.
#
#   make dev          Full RaaS stack (Chroma + Postgres); dev env sync + hot reload
#   make prod         Same stack as dev; prod env sync (stricter .env check)
#   make dev-pgvector Slim pgvector-only (no Chroma) — optional for index.backend: pgvector
#   make gpu          Production RaaS + GPU on model servers
#   make observe      Production RaaS + Grafana / Tempo / Prometheus
#   make down         Stop all containers
#   make dev-recreate Rebuild/recreate containers; keeps .data/ model cache + Chroma volumes
#   make chroma-reset Remove containers + Chroma/projects volumes (destructive)
#   make dev-urls     Print local service URLs
#   make logs         Tail all container logs
#   make ps           Show container status
#   make build        Rebuild all images without starting
#   make build-all    Prod/share images via scripts/docker/build-all.sh (INCLUDE_JINA=1 for Jina)

RAAS  = docker compose -f docker-compose.yml -f docker-compose.raas.yml
PGVECTOR = $(RAAS) -f docker-compose.pgvector.yml
LIVE  = $(RAAS) -f docker-compose.dev.yml
PGVECTOR_LIVE = $(PGVECTOR) -f docker-compose.dev.yml
PROFILE_CHROMA = --profile chroma
PROFILE_PGVECTOR = --profile pgvector
PROFILES_STACK = $(PROFILE_CHROMA) $(PROFILE_PGVECTOR)
PROFILES_PGVECTOR_ONLY = $(PROFILE_PGVECTOR)
ENV_FILE = $(wildcard .env)
ENV_LOCAL = $(wildcard .env.local)
# versions.env is always loaded first — it defines image tags (CHROMA_VERSION, REDIS_VERSION etc.)
COMPOSE_ENV_FILES = --env-file versions.env $(if $(ENV_FILE),--env-file .env,) $(if $(ENV_LOCAL),--env-file .env.local,)

.PHONY: dev dev-pgvector dev-qdrant prod pgvector gpu observe down dev-recreate logs ps build build-all chroma-reset dev-urls preflight preflight-for-up sync-env-dev sync-env-prod bootstrap-secrets lock k8s-diff k8s-secret k8s-apply k8s-provision-tenant ops-deploy-checklist hooks scan eval-retrieval check-branding bench bench-gate bench-fetch

## Regenerate all Docker lock files from their respective requirements-*.txt sources.
## Run this whenever you change versions in requirements-*.txt or pyproject.toml,
## then commit versions.env + all *.lock files together in one PR.
lock:
	uv pip compile docker/api/requirements-cpu.txt \
	    -o docker/api/requirements-cpu.lock \
	    --generate-hashes --only-binary :all: \
	    --python-version 3.14 --python-platform linux
	uv pip compile docker/model-server/requirements-gpu.txt \
	    -o docker/model-server/requirements-gpu.lock \
	    --generate-hashes --only-binary :all: \
	    --python-version 3.14 --python-platform linux
	uv pip compile docker/model-server/requirements-gpu.txt \
	    -o docker/model-server/requirements-cpu.lock \
	    --generate-hashes --only-binary :all: \
	    --python-version 3.14 --python-platform linux \
	    --extra-index-url https://download.pytorch.org/whl/cpu \
	    --index-strategy unsafe-best-match

## Install git hooks (run once after cloning).
hooks:
	git config core.hooksPath .githooks
	@echo "Git hooks installed. Trivy will scan images before every push."

## Scan local Docker images for CVEs (HIGH/CRITICAL, fixable only).
scan:
	bash scripts/docker/scan-images.sh

sync-env-dev:
	python scripts/sync_env.py --profile dev --create --merge-missing

sync-env-prod:
	python scripts/sync_env.py --profile prod --create --merge-missing

bootstrap-secrets:
	python scripts/bootstrap_dev_secrets.py

preflight:
	python scripts/dev_stack_preflight.py

preflight-for-up: sync-env-dev
	python scripts/sync_env.py --profile dev --check
	python scripts/dev_stack_preflight.py --for-compose-up

preflight-for-prod: sync-env-prod
	python scripts/sync_env.py --profile prod --check
	python scripts/dev_stack_preflight.py --for-compose-up

dev: preflight-for-up
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) up --build

## pgvector index backend — Postgres only (no Chroma container).
dev-pgvector: preflight-for-up
	$(PGVECTOR_LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_PGVECTOR_ONLY) up --build

## Reserved for a future Qdrant compose service.
dev-qdrant:
	@echo "dev-qdrant: Qdrant compose profile not implemented yet."
	@echo "Track index.backend: qdrant in kb.project.yaml; use k8s or external Qdrant for now."
	@exit 1

prod: preflight-for-prod
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) up --build

## Alias for dev-pgvector.
pgvector: dev-pgvector

gpu: preflight-for-prod
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) -f docker-compose.gpu.yml up --build

observe: preflight-for-prod
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) -f docker-compose.observability.yml up --build

down:
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) down

# Recreate containers from latest code/images without wiping model-server HF cache (.data/) or Chroma volumes.
dev-recreate: preflight-for-up
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) down --remove-orphans
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) build api ingest-worker bge ui
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) up -d --force-recreate

chroma-reset:
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) down -v

dev-urls: preflight
	@:

logs:
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) logs -f

ps:
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) ps

build:
	$(LIVE) $(COMPOSE_ENV_FILES) $(PROFILES_STACK) build

## Preview what k8s-apply will change (no cluster changes made).
k8s-diff:
	kubectl diff -k k8s/

## Create smartd-identity Secret from .env (or generated dev values).
k8s-secret:
	bash scripts/k8s/create-identity-secret.sh

## Apply all K8s manifests via Kustomize. Run k8s-secret first.
k8s-apply: k8s-secret
	kubectl apply -k k8s/

## Run migrations + k8s prep; applies to cluster when kubectl is configured.
## Example: make ops-deploy-checklist TENANT_ORG_ID=acme TENANT_TIER=growth
ops-deploy-checklist:
	powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ops/run-deploy-checklist.ps1

## Provision per-tenant namespace + quota + scoped ingest worker.
## Example: make k8s-provision-tenant ORG_ID=acme TIER=growth
k8s-provision-tenant:
ifndef ORG_ID
	$(error ORG_ID is required, e.g. make k8s-provision-tenant ORG_ID=acme TIER=starter)
endif
	bash scripts/k8s/provision-tenant.sh

# All prod/share images (+ optional Jina via INCLUDE_JINA=1; add UP=1 for --up recreate)
build-all:
	bash scripts/docker/build-all.sh --dual-tag-api $(if $(INCLUDE_JINA),--include-jina,) $(if $(UP),--up,)

eval-retrieval:
	python -m local_rag.eval.run_retrieval_eval --gold eval/retrieval_gold.jsonl --top-k 5 --min-recall 0

## Public SciFact retrieval benchmark (downloads dataset; models must already be local).
bench:
	python -m local_rag.bench fetch-dataset
	python -m local_rag.bench run --dataset scifact --offline --max-docs 650 --max-queries 50

## Fast regression gate on the committed fixture. Fails if Recall@5/MRR@10 drop past the baseline.
bench-gate:
	python -m pytest tests/test_bench_metrics.py tests/test_bench_dataset.py tests/test_bench_gate.py tests/test_bench_fetch.py tests/test_bench_cost.py -q -o addopts=
	python -m local_rag.bench gate

## Manual opt-in weight download. Never runs unless you invoke this target.
bench-fetch:
	python -m local_rag.bench fetch-dataset
	python -m local_rag.bench fetch-models --allow-download

## Fail if legacy RFP product identifiers reappear in platform code paths.
check-branding:
	python -m pytest tests/test_platform_branding_guard.py -q
