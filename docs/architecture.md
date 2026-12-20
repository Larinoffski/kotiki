# Architecture

## Context

Kotiki is a shared browser game. The first release lets players join a team,
place cats on a common board, and see changes from other browsers. The game
can send traffic to the Go metering service and broadcast hub.

## Components

- FastAPI serves the browser page and the game API.
- Pydantic validates API inputs and metering events and defines API response schemas.
- PostgreSQL stores players and the latest placement in each cell.
- The browser draws the board on an HTML canvas.

## Data flow

A player joins a team and submits a placement to the API. The application
validates the move and stores it in PostgreSQL. The first round uses a board of
64 × 64 cells with one logical pixel per cell. Both dimensions are set at
startup and fixed for the round.

The same transaction records a placement in the metering outbox. Once the
transaction commits, the app can notify the broadcast hub on the `field`
topic. Once Gohl accepts an outbox batch, the sender invalidates the local
leaderboard cache and notifies the hub on the `leaderboard` topic.

With the hub enabled, the browser gets field notifications through the game
API's SSE relay and fetches the authoritative field snapshot. It polls the
snapshot once per second while the stream is unavailable or disabled.

## Observability

The opt-in `observability` Compose profile provisions Prometheus and Grafana.
Prometheus scrapes the game at `app:8000/metrics`, the hub at
`hub:8080/metrics` and Gohl's internal endpoint at
`metering-app:9090/metrics`. The game counts committed placements and reads
the current state of pending metering events. Grafana uses the internal
Prometheus data source and exposes its UI on the host loopback interface.

The dashboards show where work accumulates. The game tracks placements and
outbox age, the hub tracks subscriber delivery and disconnects, and Gohl
tracks event ingestion, queue depth and write latency.

Decisions behind this design are recorded in [adr/](adr/).
