# 0026. Relay broadcast events through the game API

## Status

Accepted

## Date

2026-12-20

## Context

The browser loads the game and its snapshots from the game API. The Go hub
publishes SSE updates and maintains a replay buffer for each topic.

## Decision

The game API relays the hub's SSE streams on the game origin. It forwards
`Last-Event-ID` and streams hub events without buffering or rewriting them.
Keep publish credentials and the hub's metrics on the internal network.

Publish field updates after the placement transaction commits. Use the
existing snapshot API to refresh the board when the browser receives an update
or needs to recover the stream. Poll snapshots during an interruption or when
the hub is disabled.

## Alternatives considered

Expose the hub directly with CORS allowed from the game origin. This would
require a browser-facing hub address and a separate access policy for its
publish and metrics endpoints.

## Consequences

The game API holds one upstream and one downstream connection per subscriber.
Publish requests use a separate connection pool. When a publication fails,
PostgreSQL still holds the committed placement and the snapshot API can
serve it.
