# 0028. Use an opt-in observability profile

## Status

Accepted

## Date

2026-12-20

## Context

The demo needs to show where latency and backlogs develop across the game,
the broadcast hub and Gohl. A normal development run can start with just the
game and its database.

## Decision

Use an opt-in `observability` Compose profile to run Prometheus and Grafana.
Prometheus reaches the metrics endpoints through the Compose network.
Provision the Prometheus data source and a dashboard per service from files
in the repository. Bind the Grafana UI to the host loopback interface.

Use a counter for committed game placements. Measure outbox depth and age
from pending events, with an index that excludes delivered history.

## Alternatives considered

Run the collectors by default. That would require monitoring services and
credentials for development runs that only need the game.

## Consequences

The ordinary application stack keeps its existing startup command. The
monitoring command includes Gohl and the hub so the three dashboards have
sources to scrape. Prometheus stores its data in a dedicated volume.
