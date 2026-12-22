BOT_PLAYERS ?= 8
BOT_SECONDS ?= 30
VIEWERS ?= 8
LOAD_SCENARIO ?= smoke

LOAD_COMPOSE = $(OBSERVABILITY_COMPOSE) -f compose.load.yaml --profile load
BOT_ARGS = --players "$(BOT_PLAYERS)" --seconds "$(BOT_SECONDS)"
GAME_LOAD_ARGS = $(BOT_ARGS) --viewers "$(VIEWERS)"
PROMETHEUS_RANGE = $(if $(PROMETHEUS_MINUTES),--minutes "$(PROMETHEUS_MINUTES)")
PROMETHEUS_QUERY = $(COMPOSE) exec -T app python - $(PROMETHEUS_RANGE)

.PHONY: bots reset-field config-load build-load load load-game load-game-http load-game-kafka
.PHONY: demo-kafka-metering-outage kafka-lag gohl-events

config-load: ## Validate the local load profile for ENV without printing values
	$(LOAD_COMPOSE) config -q

bots: ## Play in the running development stack with local bots
	$(COMPOSE) exec -T app python load/bots.py $(BOT_ARGS)

reset-field: ## Clear all cells in the running local development field
	@test "$(ENV)" = dev || { printf '%s\n' 'reset-field requires ENV=dev.' >&2; exit 1; }
	$(COMPOSE) exec -T app python load/reset_field.py

build-load: ## Build the pinned k6 image with SSE support
	$(LOAD_COMPOSE) build load

load: ## Run the selected SSE load scenario against the local hub
	$(LOAD_COMPOSE) run --rm --no-deps -e LOAD_SCENARIO="$(LOAD_SCENARIO)" load run -o experimental-prometheus-rw /load/hub.js

load-game: LOAD_GAME_TRANSPORT =
load-game: ## Run local gameplay with viewers following real field updates

load-game-http: LOAD_GAME_TRANSPORT = http
load-game-http: ## Run gameplay load against the HTTP stack

load-game-kafka: LOAD_GAME_TRANSPORT = kafka
load-game-kafka: ## Run gameplay load against the Kafka stack

load-game load-game-http load-game-kafka:
	$(COMPOSE) exec -T --interactive=false app sh -ec '\
		transport=$${KOTIKI_EVENT_TRANSPORT:-http}; \
		if [ -n "$$1" ] && [ "$$transport" != "$$1" ]; then \
			printf "Start the stack in %s mode first (running: %s).\n" "$$1" "$$transport" >&2; exit 1; \
		fi; \
		printf "Event transport: %s\n" "$$transport"; \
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
