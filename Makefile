# SmartD — Docker Compose shortcuts
#
# Requires GNU make (Linux/macOS) or Git Bash / WSL on Windows.
# Without make: copy the docker compose line from the target and run it directly.
#
#   make dev          RaaS stack — source bind-mounts + hot reload  (LOCAL_RAG_DEV_MODE=1)
#   make prod         RaaS stack — baked images, production flags   (LOCAL_RAG_DEV_MODE=0)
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
DEV   = $(RAAS) -f docker-compose.dev.yml
ENV_FILE = $(wildcard .env)
ENV_LOCAL = $(wildcard .env.local)
# versions.env is always loaded first — it defines image tags (CHROMA_VERSION, REDIS_VERSION etc.)
COMPOSE_ENV_FILES = --env-file versions.env $(if $(ENV_FILE),--env-file .env,) $(if $(ENV_LOCAL),--env-file .env.local,)

.PHONY: dev prod gpu observe down dev-recreate logs ps build build-all chroma-reset dev-urls preflight preflight-for-up sync-env-dev sync-env-prod lock k8s-diff k8s-apply hooks scan

## Regenerate all Docker lock files from their respective requirements-*.txt sources.
## Run this whenever you change versions in requirements-*.txt or pyproject.toml,
## then commit versions.env + all *.lock files together in one PR.
lock:
	uv pip compile docker/api/requirements-cpu.txt \
	    -o docker/api/requirements-cpu.lock \
	    --generate-hashes --only-binary :all: \
	    --python-version 3.11 --python-platform linux
	uv pip compile docker/model-server/requirements-gpu.txt \
	    -o docker/model-server/requirements-gpu.lock \
	    --generate-hashes --only-binary :all: \
	    --python-version 3.11 --python-platform linux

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

preflight:
	python scripts/dev_stack_preflight.py

preflight-for-up: sync-env-dev
	python scripts/dev_stack_preflight.py --for-compose-up

dev: preflight-for-up
	$(DEV) $(COMPOSE_ENV_FILES) up --build

prod: sync-env-prod
	$(RAAS) $(COMPOSE_ENV_FILES) up --build

gpu: sync-env-prod
	$(RAAS) $(COMPOSE_ENV_FILES) -f docker-compose.gpu.yml up --build

observe: sync-env-prod
	$(RAAS) $(COMPOSE_ENV_FILES) -f docker-compose.observability.yml up --build

down:
	$(RAAS) $(COMPOSE_ENV_FILES) down

# Recreate containers from latest code/images without wiping model-server HF cache (.data/) or Chroma volumes.
dev-recreate: preflight-for-up
	$(DEV) $(COMPOSE_ENV_FILES) down --remove-orphans
	$(DEV) $(COMPOSE_ENV_FILES) build api ingest-worker model-server ui
	$(DEV) $(COMPOSE_ENV_FILES) up -d --force-recreate

chroma-reset:
	$(RAAS) $(COMPOSE_ENV_FILES) down -v

dev-urls: preflight
	@:

logs:
	$(RAAS) $(COMPOSE_ENV_FILES) logs -f

ps:
	$(RAAS) $(COMPOSE_ENV_FILES) ps

build:
	$(RAAS) $(COMPOSE_ENV_FILES) build

## Preview what k8s-apply will change (no cluster changes made).
k8s-diff:
	kubectl diff -k k8s/

## Apply all K8s manifests via Kustomize. Image versions come from k8s/kustomization.yaml.
## Keep kustomization.yaml images.newTag values in sync with versions.env.
k8s-apply:
	kubectl apply -k k8s/

# All prod/share images (+ optional Jina via INCLUDE_JINA=1)
build-all:
	bash scripts/docker/build-all.sh --dual-tag-api $(if $(INCLUDE_JINA),--include-jina,)
