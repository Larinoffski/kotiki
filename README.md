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
include without pulling images using `make config-metering ENV=test
ENV_FILE=.env.example`; stop the stack with `make down-metering`. The remote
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

## Project structure

- `compose.yaml` defines the development and test stack.
- [docs/architecture.md](docs/architecture.md) describes the game and its service integrations.
- [docs/adr/](docs/adr/) records project decisions.

## Development

The `dev` environment mounts the current source and tests into the existing
`app` container. Uvicorn reloads Python and JavaScript changes. After making a
change, run a focused test in the existing container, for example:

```sh
docker exec kotiki-app-1 pytest -p no:cacheprovider -q /app/tests/test_web.py
```

This runs against the configured development database. Some test modules clear
database tables, so choose a focused test that does not alter data when the
development board must be preserved. `make test` runs the full suite in a
separate container and should be reserved for an isolated test database.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

TBD
