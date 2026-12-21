ifeq ($(origin ENV), undefined)
test: ENV = test
endif
ifeq ($(origin ENV_FILE), undefined)
lint test: CHECK_BASE_ENV_FILE = $(if $(filter test,$(ENV)),$(wildcard .env.dev))
endif
ifeq ($(filter true 1,$(CI)),)
test: TEST_SOURCE_COMPOSE = $(if $(filter test,$(ENV)),-f compose.dev.yaml)
test: TEST_BUILD = $(if $(filter dev test,$(ENV)),,--build)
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
METERING_BRIDGE_REPLICAS ?= 1
GAME_LOAD_ARGS = --players "$(BOT_PLAYERS)" --viewers "$(VIEWERS)" --seconds "$(BOT_SECONDS)"
PROMETHEUS_RANGE = $(if $(PROMETHEUS_MINUTES),--minutes "$(PROMETHEUS_MINUTES)")

COMPOSE = docker compose -f compose.yaml $(if $(CHECK_BASE_ENV_FILE),--env-file "$(CHECK_BASE_ENV_FILE)") --env-file "$(ENV_FILE)"
DEV_COMPOSE = $(if $(filter dev,$(ENV)),-f compose.dev.yaml)
COMPOSE += $(DEV_COMPOSE)
LINT_RUN = $(if $(filter dev,$(ENV)),exec -T,run --build --rm --no-deps)
METERING_COMPOSE = $(COMPOSE) -f compose.metering.yaml
HUB_COMPOSE = $(COMPOSE) -f compose.hub.yaml
TEST_COMPOSE = $(COMPOSE) $(TEST_SOURCE_COMPOSE) -f compose.test.yaml
TEST_BUILD = --build
STACK_COMPOSE = $(METERING_COMPOSE) -f compose.hub.yaml
STACK_SERVICES = app db metering-app hub
KAFKA_COMPOSE = $(METERING_COMPOSE) -f compose.kafka.yaml --profile kafka
KAFKA_SERVICES = $(STACK_SERVICES) kafka metering-bridge
OBSERVABILITY_COMPOSE = $(STACK_COMPOSE) -f compose.observability.yaml --profile observability
KAFKA_OBSERVABILITY_COMPOSE = $(KAFKA_COMPOSE) -f compose.observability.yaml -f compose.kafka.observability.yaml --profile observability
LOAD_COMPOSE = $(OBSERVABILITY_COMPOSE) -f compose.load.yaml --profile load
PROMETHEUS_QUERY = $(COMPOSE) exec -T app python - $(PROMETHEUS_RANGE)

.DEFAULT_GOAL := help
.PHONY: help config config-metering config-hub up up-metering up-hub down down-metering down-hub ps logs sh test-db test lint fmt hooks
.PHONY: config-stack up-stack config-kafka config-kafka-observability up-kafka up-kafka-observability stop-kafka stop-kafka-observability test-kafka-bridge
.PHONY: config-observability up-observability stop-observability
.PHONY: bots reset-field config-load build-load load load-game load-game-http load-game-kafka
.PHONY: demo-kafka-metering-outage
.PHONY: kafka-lag gohl-events

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

config: ## Validate Compose for ENV without printing values
	$(COMPOSE) config -q

config-metering: ## Validate the opt-in metering stack for ENV without printing values
	$(METERING_COMPOSE) config -q

config-hub: ## Validate the opt-in broadcast stack for ENV without printing values
	$(HUB_COMPOSE) config -q

config-stack: ## Validate the combined game, metering and hub stack for ENV
	$(STACK_COMPOSE) config -q

config-kafka: ## Validate the Kafka stack without printing values
	$(KAFKA_COMPOSE) config -q

config-kafka-observability: ## Validate the Kafka monitoring profile without printing values
	$(KAFKA_OBSERVABILITY_COMPOSE) config -q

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

up-stack: ## Start Kotiki, Gohl and the hub
	$(STACK_COMPOSE) up -d --build $(STACK_SERVICES)

up-kafka: ## Start Kotiki with Kafka and the Gohl metering bridge
	$(KAFKA_COMPOSE) up --wait --build --scale metering-bridge=$(METERING_BRIDGE_REPLICAS) $(KAFKA_SERVICES)

up-kafka-observability: ## Start the Kafka stack with Prometheus and Grafana
	$(KAFKA_OBSERVABILITY_COMPOSE) up --wait --build --scale metering-bridge=$(METERING_BRIDGE_REPLICAS) $(KAFKA_SERVICES) kafka-exporter prometheus grafana

stop-kafka: ## Stop the Kafka broker and metering bridge
	$(KAFKA_COMPOSE) stop metering-bridge kafka

stop-kafka-observability: ## Stop Prometheus, Grafana and the Kafka exporter
	$(KAFKA_OBSERVABILITY_COMPOSE) stop prometheus grafana kafka-exporter

up-observability: ## Start Kotiki, Gohl, the hub, Prometheus and Grafana
	$(OBSERVABILITY_COMPOSE) up -d --build $(STACK_SERVICES) prometheus grafana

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
	$(COMPOSE) exec -T --interactive=false app python load/game.py $(GAME_LOAD_ARGS)

load-game-http: LOAD_GAME_TRANSPORT = http
load-game-http: ## Run gameplay load against the HTTP stack

load-game-kafka: LOAD_GAME_TRANSPORT = kafka
load-game-kafka: ## Run gameplay load against the Kafka stack

load-game-http load-game-kafka:
	$(COMPOSE) exec -T --interactive=false app sh -ec '\
		if [ "$${KOTIKI_EVENT_TRANSPORT:-http}" != "$$1" ]; then \
			printf "Start the stack in %s mode first.\n" "$$1" >&2; exit 1; \
		fi; \
		shift; exec python load/game.py "$$@"' sh "$(LOAD_GAME_TRANSPORT)" $(GAME_LOAD_ARGS)

demo-kafka-metering-outage: ## Run gameplay while the local Gohl database is stopped
	@test "$(ENV)" = dev || { printf '%s\n' 'This scenario requires ENV=dev.' >&2; exit 1; }
	@$(COMPOSE) exec -T app sh -ec 'test "$${KOTIKI_EVENT_TRANSPORT:-http}" = kafka' || { \
		printf '%s\n' 'Start the Kafka stack first.' >&2; exit 1; }
	@$(KAFKA_COMPOSE) ps --status running --services metering-postgres | grep -qx metering-postgres || { \
		printf '%s\n' 'The local Gohl database must be running first.' >&2; exit 1; }
	$(KAFKA_COMPOSE) stop metering-postgres && ( \
		trap '$(KAFKA_COMPOSE) start metering-postgres' EXIT; \
		$(MAKE) load-game-kafka && sleep 6 \
	)

kafka-lag: ## Query Kafka consumer lag by group from Prometheus
	$(PROMETHEUS_QUERY) 'sum by (consumergroup) (kafka_consumergroup_lag{job="kotiki-kafka",topic="cat.placed"} >= 0)' < load/prometheus.py

gohl-events: ## Query Gohl written and duplicate event counters from Prometheus
	$(PROMETHEUS_QUERY) 'sum by (__name__) ({job="gohl",__name__=~"metering_events_(written|duplicates)_total"})' < load/prometheus.py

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
	$(TEST_COMPOSE) run $(TEST_BUILD) --rm --no-deps -e COVERAGE_FILE=/tmp/.coverage -e PYTEST_ADDOPTS='-p no:cacheprovider' app pytest --cov=kotiki --cov-report=term-missing

test-kafka-bridge: ## Test the Kafka-to-Gohl bridge
	docker run --rm -v "$(CURDIR)/bridge/metering:/src:ro" -w /src golang:1.26.12-bookworm go test -mod=readonly ./...

lint: ## Run linters in the running dev app by default
	$(COMPOSE) $(LINT_RUN) -e FORCE_COLOR=1 -e MYPY_FORCE_COLOR=1 app sh -ec '\
		lint_cache="/tmp/kotiki-lint-$$(id -u)"; \
		(umask 077 && mkdir -p "$$lint_cache"); \
		export XDG_CACHE_HOME="$$lint_cache"; \
		export PYRIGHT_PYTHON_CACHE_DIR="$$lint_cache/pyright"; \
		run_check() { label="$$1"; shift; printf "\033[1;36m%s\033[0m\n" "$$label"; "$$@"; }; \
		run_check "Ruff lint" ruff check --color always src tests migrations load && \
		run_check "Ruff format" ruff format --check --color always src tests migrations load && \
		run_check "Pylint" pylint --output-format=colorized --score=no --disable=all \
			--enable=cyclic-import,unreachable,useless-super-delegation src/kotiki load && \
		run_check "Flake8" flake8 --color=always --select=C901 --max-complexity=15 src/kotiki load && \
		run_check "mypy" mypy src/kotiki load && \
		run_check "Pyright" pyright --pythonpath "$$(command -v python)" && \
		run_check "Bandit" bandit -q -r src/kotiki load && \
		run_check "pip-audit" pip-audit --strict --cache-dir "$$lint_cache/pip-audit"'

fmt: ## Format code
	$(COMPOSE) run --build --rm --no-deps tooling sh -ec 'ruff format src tests migrations && ruff check --fix src tests migrations'

hooks: ## Install the pre-commit hook from .githooks/
	git config core.hooksPath .githooks
