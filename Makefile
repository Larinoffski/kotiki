ENV ?= dev
ENV_FILE ?= .env.$(ENV)
export APP_ENV := $(ENV)
export HOST_UID := $(shell id -u)
export HOST_GID := $(shell id -g)

COMPOSE = docker compose -f compose.yaml --env-file "$(ENV_FILE)"

.DEFAULT_GOAL := help
.PHONY: help config up down ps logs sh test lint fmt hooks

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

config: ## Validate Compose for ENV without printing values
	$(COMPOSE) config -q

up: ## Start services in the background
	$(COMPOSE) up -d

down: ## Stop services
	$(COMPOSE) down

ps: ## List services
	$(COMPOSE) ps

logs: ## Follow service logs
	$(COMPOSE) logs -f

sh: ## Open a shell in the app container
	$(COMPOSE) exec app sh

test: ## Run tests
	@echo "test: not configured yet" >&2; exit 1

lint: ## Run linters and static analysis
	@echo "lint: not configured yet" >&2; exit 1

fmt: ## Format code
	@echo "fmt: not configured yet" >&2; exit 1

hooks: ## Install the pre-commit hook from .githooks/
	@echo "hooks: not configured yet" >&2; exit 1
