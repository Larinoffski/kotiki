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

## Project structure

- `compose.yaml` defines the development and test stack.
- [docs/architecture.md](docs/architecture.md) describes the game and its service integrations.
- [docs/adr/](docs/adr/) records project decisions.

## Development

Use `make test`, `make lint`, and `make fmt` to verify changes. The application and tooling run in Docker.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

TBD
