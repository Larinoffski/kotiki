# Architecture

## Context

Kotiki is a shared browser game where teams compete for space on a pixel-cat
canvas. Players join a team, place cats on a common board, and see changes
from other browsers. The game reports usage to the Gohl metering service,
either over HTTP or through Kafka and the Go bridge in `bridge/metering/`, and
publishes field updates through the Kotiki Hub broadcast service.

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

In HTTP mode, the same transaction records a placement in the metering outbox.
Once the transaction commits, the app can notify the broadcast hub on the
`field` topic. Once Gohl accepts an outbox batch, the sender invalidates the
local leaderboard cache and notifies the hub on the `leaderboard` topic.

With the hub enabled, the browser gets field notifications through the game
API's SSE relay and fetches the authoritative field snapshot. It polls the
snapshot once per second while the stream is unavailable or disabled.

### Kafka mode

When the Kafka profile is active, the placement transaction stores one
`cat.placed` event in a separate outbox. Kotiki publishes it with the team as
the key. The Go bridge reads the event to send a metering batch to Gohl.
Kotiki Hub reads the same event in its own consumer group and emits its
public fields on the existing SSE stream. The game still reads totals from
the Gohl HTTP API. See [ADR 0032](adr/0032-add-an-opt-in-kafka-event-transport.md).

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

The Kafka monitoring profile also scrapes Kafka Exporter. Its dashboard
shows the lag of the metering and hub consumer groups by topic partition.

Decisions behind this design are recorded in [adr/](adr/).
