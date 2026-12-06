# kotiki

Kotiki is a demo of a shared pixel-cat canvas where players compete for space. The game will generate traffic for Go services that count placements and broadcast updates to browsers.

The repository currently contains the project scaffold. The game and service integrations are planned.

## Getting started

Prerequisites: Docker with Compose v2, `make`.

```sh
cp .env.example .env.dev
```

Set `POSTGRES_PASSWORD` in `.env.dev`, then start the application.

```sh
make up
```

The application responds at `http://localhost:8000/healthz` by default.

Environments and secrets: [envs/README.md](envs/README.md). `make help` lists all targets.

## Project structure

- `compose.yaml` defines the development and test stack.
- [docs/architecture.md](docs/architecture.md) describes the game and its service integrations.
- [docs/adr/](docs/adr/) records project decisions.

## Development

Use `make test` and `make lint` to verify changes once the application stack is configured.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

TBD
