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
#   make logs         Tail all container logs
#   make ps           Show container status
#   make build        Rebuild all images without starting

RAAS  = docker compose -f docker-compose.yml -f docker-compose.raas.yml
DEV   = $(RAAS) -f docker-compose.dev.yml

.PHONY: dev prod gpu observe down logs ps build

dev:
	$(DEV) up --build

prod:
	$(RAAS) up --build

gpu:
	$(RAAS) -f docker-compose.gpu.yml up --build

observe:
	$(RAAS) -f docker-compose.observability.yml up --build

down:
	$(RAAS) down

logs:
	$(RAAS) logs -f

ps:
	$(RAAS) ps

build:
	$(RAAS) build
