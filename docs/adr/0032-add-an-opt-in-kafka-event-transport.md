# 0032. Add an opt-in Kafka event transport

## Status

Accepted

## Date

2026-12-20

## Context

The direct HTTP stack works for the game, metering, and the broadcast hub.
The project also needs a way to compare direct delivery with a replayable event
log under the same gameplay workload.

## Decision

Keep HTTP as the default. Use a separate Compose configuration to run a single
Apache Kafka broker in KRaft mode and switch placement delivery to Kafka.
Store the placement and its `cat.placed` event in the same PostgreSQL
transaction. Use the team as the Kafka key and keep the original event ID
across delivery attempts. The publisher removes an outbox row after a broker
acknowledgement. The two team keys map to distinct partitions with the chosen
partition count and the client's default partitioner.

The metering bridge and Kotiki Hub use independent consumer groups. The bridge
projects placement records onto the existing Gohl HTTP contract. It commits
offsets after Gohl accepts the batch or after Kafka acknowledges the dead-letter
records for a batch Gohl rejects with HTTP 400. The hub projects placement
records onto the public field stream. The browser continues to read the game
API's SSE relay and field snapshots.

## Alternatives considered

- Send each event to Kafka in the request handler. This would put broker
  latency on the placement path and allow a committed move to lose its event
  during a broker outage.
- Replace the direct HTTP stack with Kafka. This would make the broker a
  prerequisite for ordinary development and remove the HTTP baseline.
- Change Gohl to consume Kafka. The bridge allows this comparison while
  preserving the existing Gohl ingestion API and deduplication contract.

## Consequences

Both the producer and the bridge can redeliver after a crash. Gohl deduplicates
by `event_id`. The hub can emit another notification and viewers refresh from
the authoritative field. A single hub instance consumes the Kafka stream for
the local profile. The direct stack remains independently runnable, and the
Kafka monitoring profile adds separate views of consumer lag.
