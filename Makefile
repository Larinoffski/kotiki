ifeq ($(origin ENV), undefined)
lint test: ENV = test
endif
ifeq ($(origin ENV_FILE), undefined)
lint test: CHECK_BASE_ENV_FILE = $(if $(filter test,$(ENV)),$(wildcard .env.dev))
endif

ENV ?= dev
ENV_FILE ?= .env.$(ENV)
export APP_ENV = $(ENV)
export HOST_UID := $(shell id -u)
export HOST_GID := $(shell id -g)
export APP_BUILD_TARGET = $(if $(filter staging production,$(ENV)),prod,dev)
export APP_USER = $(if $(filter staging production,$(ENV)),10001:10001,$(HOST_UID):$(HOST_GID))
BOT_PLAYERS ?= 8
BOT_SECONDS ?= 30
VIEWERS ?= 8
LOAD_SCENARIO ?= smoke

COMPOSE = docker compose -f compose.yaml $(if $(CHECK_BASE_ENV_FILE),--env-file "$(CHECK_BASE_ENV_FILE)") --env-file "$(ENV_FILE)"
DEV_COMPOSE = $(if $(filter dev,$(ENV)),-f compose.dev.yaml)
COMPOSE += $(DEV_COMPOSE)
METERING_COMPOSE = $(COMPOSE) -f compose.metering.yaml
HUB_COMPOSE = $(COMPOSE) -f compose.hub.yaml
TEST_COMPOSE = $(COMPOSE) -f compose.test.yaml
OBSERVABILITY_COMPOSE = $(METERING_COMPOSE) -f compose.hub.yaml -f compose.observability.yaml --profile observability
LOAD_COMPOSE = $(OBSERVABILITY_COMPOSE) -f compose.load.yaml --profile load

.DEFAULT_GOAL := help
.PHONY: help config config-metering config-hub up up-metering up-hub down down-metering down-hub ps logs sh test-db test lint fmt hooks
.PHONY: config-observability up-observability stop-observability
.PHONY: bots reset-field config-load build-load load load-game

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

config: ## Validate Compose for ENV without printing values
	$(COMPOSE) config -q

config-metering: ## Validate the opt-in metering stack for ENV without printing values
	$(METERING_COMPOSE) config -q

config-hub: ## Validate the opt-in broadcast stack for ENV without printing values
	$(HUB_COMPOSE) config -q

config-observability: ## Validate the observability profile for ENV without printing values
	$(OBSERVABILITY_COMPOSE) config -q

config-load: ## Validate the local load profile for ENV without printing values
	$(LOAD_COMPOSE) config -q

up: ## Start services in the background
	$(COMPOSE) up -d --build app db

down: ## Stop services
	$(COMPOSE) down

up-metering: ## Start the app, database, and opt-in metering service
	$(METERING_COMPOSE) up -d --build app db metering-app

down-metering: ## Stop the opt-in metering stack
	$(METERING_COMPOSE) down

up-hub: ## Start the app, database, and opt-in broadcast hub
	$(HUB_COMPOSE) up -d --build app db hub

down-hub: ## Stop the opt-in broadcast stack
	$(HUB_COMPOSE) down

up-observability: ## Start Kotiki, Gohl, the hub, Prometheus and Grafana
	$(OBSERVABILITY_COMPOSE) up -d --build app db metering-app hub prometheus grafana

stop-observability: ## Stop Prometheus and Grafana
	$(OBSERVABILITY_COMPOSE) stop prometheus grafana

bots: ## Play in the running development stack with local bots
	$(COMPOSE) exec -T app python load/bots.py --players "$(BOT_PLAYERS)" --seconds "$(BOT_SECONDS)"

reset-field: ## Clear all cells in the running local development field
	@test "$(ENV)" = dev || { printf '%s\n' 'reset-field requires ENV=dev.' >&2; exit 1; }
	$(COMPOSE) exec -T app python load/reset_field.py

build-load: ## Build the pinned k6 image with SSE support
	$(LOAD_COMPOSE) build load

load: ## Run the selected SSE load scenario against the local hub
	$(LOAD_COMPOSE) run --rm --no-deps -e LOAD_SCENARIO="$(LOAD_SCENARIO)" load run -o experimental-prometheus-rw /load/hub.js

load-game: ## Run local gameplay with viewers following real field updates
	$(COMPOSE) exec -T app python load/game.py --players "$(BOT_PLAYERS)" --viewers "$(VIEWERS)" --seconds "$(BOT_SECONDS)"

ps: ## List services
	$(COMPOSE) ps

logs: ## Follow service logs
	$(COMPOSE) logs -f app db

sh: ## Open a shell in the app container
	$(COMPOSE) exec app sh

test-db: ## Prepare the isolated test database on the local PostgreSQL server
	$(COMPOSE) up -d --wait db
	$(TEST_COMPOSE) run --build --rm --no-deps app python tests/prepare_database.py

test: ## Run tests using the isolated test database
	$(TEST_COMPOSE) run --build --rm --no-deps -e COVERAGE_FILE=/tmp/.coverage -e PYTEST_ADDOPTS='-p no:cacheprovider' app pytest --cov=kotiki --cov-report=term-missing

lint: ## Run linters and static analysis
	$(COMPOSE) run --build --rm --no-deps -e XDG_CACHE_HOME=/tmp/cache app sh -ec 'ruff check src tests migrations load && ruff format --check src tests migrations load && mypy src/kotiki load && bandit -q -r src/kotiki load && pip-audit --strict'

fmt: ## Format code
	$(COMPOSE) run --build --rm --no-deps tooling sh -ec 'ruff format src tests migrations && ruff check --fix src tests migrations'

hooks: ## Install the pre-commit hook from .githooks/
	git config core.hooksPath .githooks
