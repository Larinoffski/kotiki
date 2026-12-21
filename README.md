# kotiki

Kotiki is a shared pixel-cat canvas. Join the red or blue team, choose a color, and place cats on the board. New cats replace the current occupant of a cell.

## Getting started

Prerequisites: Docker with Compose v2 and `make`.

```sh
cp .env.example .env.dev
```

Set `POSTGRES_PASSWORD` in `.env.dev`, then start the application:

```sh
make up
```

Open [http://localhost:8000](http://localhost:8000) to play. The board refreshes once per second. One browser profile represents one player; use a separate profile to join as another player. `make help` lists all targets.

Environments and secrets: [envs/README.md](envs/README.md).

## Optional metering service

To run the opt-in Gohl metering service, set `METERING_IMAGE` and the metering
credentials in `.env.dev`, then start the application stack with:

```sh
make up-metering
```

This target starts `app`, `db`, and `metering-app`. Validate the remote Compose
include without pulling service images using `make config-metering`. Stop the
stack with `make down-metering`. The remote
include is pinned to Gohl `v1.0.0`, and `METERING_IMAGE` is pinned to its
registry digest in `.env.example`. Update the include version and image digest
together when changing Gohl releases. See [ADR 0022](docs/adr/0022-opt-in-gohl-compose-include.md).

## Optional broadcast hub

Set `HUB_IMAGE` to a digest-pinned Kotiki Hub image and set
`HUB_PUBLISH_TOKEN` to a publish token of at least 32 characters in the
selected environment file. Start the services in the Kotiki Compose project:

```sh
make up-hub
```

The browser uses a same-origin SSE stream for field updates and refreshes its
snapshot on reconnect. Without the hub, it refreshes the field once per second.
Use two browser profiles to check live updates. Disconnect one profile, place a
cat from the other, then reconnect the first profile and check its field.
See [ADR 0026](docs/adr/0026-relay-broadcast-events-through-the-game-api.md).

## Combined stack

Set the metering and hub settings above in `.env.dev`, then start Kotiki,
Gohl and the hub together:

```sh
make up-stack
```

The game, both PostgreSQL services and the hub share the `kotiki` Compose
project. Compose includes Gohl's versioned service definition and the local
hub fragment. `make config-stack` validates the combined configuration without
starting services or pulling their images. See
[ADR 0030](docs/adr/0030-compose-the-integrated-game-stack.md).

```mermaid
flowchart LR
    Browser[Browser] -->|Moves and snapshot requests| Game[Kotiki API]
    Game -->|Field and leaderboard SSE| Browser
    Game -->|Placements and outbox| GameDB[(Kotiki PostgreSQL)]
    Game -->|Metering batches and usage queries| Gohl[Gohl]
    Gohl -->|Metering records| MeteringDB[(Gohl PostgreSQL)]
    Game -->|Publish field and leaderboard updates| Hub[Kotiki Hub]
    Hub -->|SSE streams| Game
```

## Observability

Set `GRAFANA_ADMIN_PASSWORD` in `.env.dev` in addition to the integrated stack
settings. Start the combined stack with Prometheus and Grafana:

```sh
make up-observability
```

Open [Grafana](http://localhost:3000) and sign in as `admin` with the
configured password. The `Kotiki` folder contains dashboards for the game,
the hub and Gohl. The game shows committed placements per second, pending
metering events and the age of the oldest pending event. The hub shows SSE
connections, delivery latency and drops. Gohl shows ingest rates, queue
utilization and batch latency.

Prometheus scrapes the services over the Compose network. Use
`make config-observability` to validate the configuration and
`make stop-observability` to stop Prometheus and Grafana while keeping the
game and its integrations running.
See [ADR 0028](docs/adr/0028-use-an-opt-in-observability-profile.md).

## Kafka mode

Use `make up-kafka` to run the game, hub, Gohl, a local Kafka broker, and the
Go metering bridge. Use `make up-kafka-observability` to add Prometheus,
Grafana, and Kafka lag metrics. The broker listens on the Compose network.
Both Kafka startup commands wait for the hub to receive its partition assignment.

`make up-stack` selects direct HTTP delivery. `make load-game-http` and
`make load-game-kafka` run the same player and viewer scenario against their
respective modes. Set `HUB_IMAGE` to a build with Kafka consumer support for
the Kafka run. See the [performance guide](docs/performance.md#compare-http-and-kafka)
and [ADR 0032](docs/adr/0032-add-an-opt-in-kafka-event-transport.md).

## Local load runs

Use `make bots` to generate real game traffic. Use `make build-load` and
`make load` to exercise the local hub with k6. The
[performance runbook](docs/performance.md) describes the scenarios, the
Grafana panels and how to record comparable results.

## Project structure

- `compose.yaml` defines the development and test stack.
- [docs/architecture.md](docs/architecture.md) describes the game and its service integrations.
- [docs/adr/](docs/adr/) records project decisions.

## Development

The `dev` environment mounts the current source and tests into the existing
`app` container. Uvicorn reloads Python and JavaScript changes.

Set the dedicated test connection in `.env.test`. For example, use
`kotiki_test` for both `TEST_POSTGRES_DB` and `TEST_POSTGRES_USER`, and set a
distinct `TEST_POSTGRES_PASSWORD`. Prepare the test database once from the
project's development stack, then run the suite:

```sh
make test-db
make test
```

`pytest` checks the connected database and role before running migrations or
collecting tests. The same rules apply to direct invocations in any container.
See [environment setup](envs/README.md) for the database privileges and CI setup.

### Lint smoke check

Run the probe from the repository root with the dev app running:

```sh
docker exec -i kotiki-app-1 sh -s < scripts/lint-probe.sh
```

| Check | Expected finding |
| --- | --- |
| **Ruff** | An unused import and a separate formatting violation. |
| **Pylint** | Unreachable code after a `return`. |
| **Flake8** | A function that exceeds the configured complexity limit. |
| **mypy** | A function with missing type annotations. |
| **Pyright** | A regular `str` passed where `LiteralString` is required. |
| **Bandit** | An `assert` in source code. This fixture suppresses Ruff's `S101` on that one line to avoid a duplicate finding. |

Each tool checks the full fixture set. The probe reports a failure if it misses
its expected diagnostic or reports a finding in another tool's fixture. The
fixtures are temporary and leave application files untouched. `pip-audit`
checks installed dependencies and runs as part of the regular `make lint`
command. See [ADR 0031](docs/adr/0031-extend-python-static-checks.md) for the
reason each tool is included.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

TBD
