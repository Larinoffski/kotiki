# Local performance runs

The scenarios use the services in the development Compose project. Run them
one at a time to keep the results attributable to a single scenario.

See [Server-Sent Events notes](sse-notes.md) for a description of the stream
and examples of SSE support in other frameworks.

## What each command measures

`make bots` generates real gameplay traffic across the stack. Each successful
placement goes through the game API, writes a cell and a metering outbox event
to PostgreSQL, and publishes a field update through the hub when it is connected.
The metering sender delivers the committed outbox event to Gohl. Use this run to
observe how the application behaves while players are actively placing cats.

`make load` targets the hub directly. k6 publishes synthetic leaderboard events
while holding SSE connections open. Use this run to measure connection capacity,
event delivery latency, and the effect of a slow subscriber. The synthetic
events leave both the field and the metering totals as they were.

## Start the stack

```sh
make up-observability
make build-load
```

Open the game and the **Kotiki** folder in Grafana. Use an absolute time range
for each recorded run so the charts and console summary cover the same window.

## Real game traffic

```sh
make bots BOT_PLAYERS=8 BOT_SECONDS=30
```

Bots join the two teams with independent sessions and place cats through the
game API. Each player sends at most one move per second and respects
`Retry-After`. The console reports committed placements and cooldowns.

Watch the game placement rate and pending outbox in **Kotiki game**, written
events in **Gohl metering**, and publication and delivery in **Kotiki Hub**.
Leave the browser open to see the actual board updates.

After the bots stop, run `make reset-field` to clear the entire development
field, including cells placed by hand. Existing sessions and metering records
are preserved. When the hub is connected, open tabs refresh after the reset.

## Hub capacity and slow readers

```sh
make load LOAD_SCENARIO=smoke
make load LOAD_SCENARIO=capacity
make load LOAD_SCENARIO=baseline
make load LOAD_SCENARIO=slow
```

| Scenario | Traffic | Expected evidence |
| --- | --- | --- |
| `smoke` | Four readers and two events per second | Accepted publishes and delivery samples |
| `capacity` | Readers ramp through 32, 128 and 272 at five events per second | The connection plateau and any HTTP 503 responses |
| `baseline` | Eight normal readers at 16 events per second | Normal-reader latency for comparison |
| `slow` | Baseline traffic with one extra reader that pauses after events | Normal-reader latency, overflow disconnects and any snapshot signal after reconnect |

The publisher uses the hub's authenticated API and sends synthetic events on
the `leaderboard` topic. These events do not change the board or Gohl totals.
The baseline and slow scenarios send equal-sized events. The slow reader
pauses after each message, then resumes with its last event ID after the first
connection ends. When the hub requests a snapshot, the returning reader fetches
the current hourly leaderboard from the game API.

Use **Kotiki load** in Grafana for active connections, connection refusals,
normal-reader delivery percentiles and snapshots requested after reconnect.
For whole-run percentiles, use `hub_delivery_seconds{reader:normal}` in the
k6 summary. The overall distribution also includes slow-reader delays.

Read the overflow count as the change in
`kotiki_hub_overflow_disconnects_total` over the run. Divide that change by
the count of `hub_connections_accepted` in the k6 summary to get the fraction
of accepted connections closed for overflow. HTTP 503 counts are admission
refusals. If the overflow counter stays flat, record zero observed overflows.

## Combined player and viewer load

The bot count controls write traffic. During a bot run, watch committed moves
per second, game API response times, and the number of pending metering events.
The k6 profile sets the subscriber count independently. The `smoke` profile
starts four readers even if there are no bots. Each synthetic message carries a
run ID and a send timestamp so k6 can identify messages from the current run
and measure delivery latency using generated traffic alone.

Use `make load-game` on the running development stack with the hub enabled.
Start with a short smoke run, then increase each role independently:

```sh
make load-game BOT_PLAYERS=2 VIEWERS=4 BOT_SECONDS=10
make load-game BOT_PLAYERS=20 VIEWERS=80 BOT_SECONDS=15
```

The runner opens the viewer connections to `/api/events/field` and reads an
initial `/api/field` snapshot before starting the same bots used by `make bots`.
Real placements trigger hub broadcasts. Viewers request snapshots in response
and coalesce events received during an in-flight refresh, as the browser does.
The console reports committed placements, cooldowns, delivered field events,
refresh counts, and p50, p95, and p99 snapshot request latency. The initial
snapshots are excluded from the refresh timings. Use **Kotiki game**,
**Kotiki Hub**, and **Gohl metering** to observe the same run.

The run fails if any requested viewer fails to connect or loses its stream,
or if a viewer records no field updates or completed refreshes. Reduce the
viewer count and repeat if the stack refuses the requested concurrency. Running
`make bots` and `make load` together exercises two concurrent workloads. The
k6 readers still receive synthetic `leaderboard` messages on their own topic.

### Compare HTTP and Kafka

Run one stack at a time on the same machine. Use the same game settings,
player count, viewer count, and duration for both runs. Use the normal
development metering and hub settings. For the Kafka run, use a hub image
with Kafka consumer support.

| Mode | Start with monitoring | Run the combined workload |
| --- | --- | --- |
| HTTP | `make up-observability` | `make load-game-http BOT_PLAYERS=20 VIEWERS=80 BOT_SECONDS=30` |
| Kafka | `make up-kafka-observability` | `make load-game-kafka BOT_PLAYERS=20 VIEWERS=80 BOT_SECONDS=30` |

If switching from Kafka to HTTP, run `make stop-kafka-observability` and
`make stop-kafka` before starting the HTTP stack. Let each run's outbox or
consumer lag drain before switching modes. Report the test window, committed
moves per second, snapshot p95, delivered field events, and viewer failures.
Compare the metering outbox in HTTP mode with the consumer lag in Kafka mode.
**Kotiki Kafka** shows outstanding records by consumer group and partition.

#### Kafka failure and replay scenarios

- **Metering database outage.** Place a cat and confirm that the metering
  group appears in the lag dashboard. Run
  `make demo-kafka-metering-outage BOT_PLAYERS=2 VIEWERS=4 BOT_SECONDS=15`.
  The target stops the local Gohl database, runs gameplay load with SSE viewers,
  and brings the database back at the end. Watch `kotiki-metering` lag grow
  during the outage and return to zero after recovery. Compare the increase in
  Gohl's written event counter with the number of committed moves.
- **Consumer rebalance.** Start with
  `make up-kafka-observability METERING_BRIDGE_REPLICAS=2`. During the run,
  stop one bridge with `docker stop kotiki-metering-bridge-2`. Verify the
  surviving consumer catches up and compare the change in Gohl totals with
  the number of accepted moves. Use an isolated run window for the comparison.

  ```sh
  make load-game-kafka BOT_PLAYERS=2 VIEWERS=4 BOT_SECONDS=20 &
  load_pid=$!
  sleep 5
  docker stop kotiki-metering-bridge-2
  wait "$load_pid"
  ```

- **Replay for a new consumer.** Connect a fresh group while the game is
  running. This command reads the retained history and prints a count and
  timestamp range when the topic has been idle for five seconds:

  ```sh
  docker exec kotiki-kafka-1 /opt/kafka/bin/kafka-console-consumer.sh \
    --bootstrap-server kafka:9092 --topic cat.placed --from-beginning \
    --group "kotiki-replay-$(date +%s)" --consumer-property enable.auto.commit=false \
    --timeout-ms 5000 |
    jq -Rs 'split("\n") | map(fromjson? | objects | select(has("occurred_at"))) |
      {events: length, earliest: (map(.occurred_at) | min), latest: (map(.occurred_at) | max)}'
  ```

  Pass `--max-messages` with the known record count for a clean exit after a
  fixed-size replay. The JSON filter ignores the Kafka CLI's startup messages.

### Watch a combined run in Grafana

Open [Grafana](http://localhost:3000) on the default local port, go to
**Dashboards → Kotiki**, and choose **Last 5 minutes** in the time picker.
Keep the dashboards open while running `make load-game`.

| Dashboard | Panels to watch |
| --- | --- |
| **Kotiki game** | **Committed placements per second** shows bot write throughput. **Pending outbox events** shows whether placements are accumulating before delivery to Gohl. |
| **Kotiki Hub** | **Active SSE connections** shows connected viewers. **Event throughput** shows accepted publications and subscriber deliveries. **Dropped events and overflow disconnects** shows delivery pressure. |
| **Gohl metering** | **Ingest throughput** shows received and written events. **Ingest queue** shows whether metering work is accumulating. |

With `VIEWERS=4`, expect about four extra active connections during the run.
Browser tabs already watching the field contribute to the same count.
Prometheus scrapes every five seconds, so a short run produces only a few
samples. For p50, p95, and p99 latency of `/api/field`, use the `make load-game`
terminal summary. The **Kotiki load** dashboard is used for the separate k6
scenario run with `make load`.

### Query Prometheus from the terminal

Run the commands from the `kotiki` checkout. The query client runs in the
existing `app` container (`kotiki-app-1`) and calls `prometheus:9090` on the
Compose network. Prometheus runs in `kotiki-prometheus-1`. It scrapes Kafka
group metrics from `kotiki-kafka-exporter-1` and Gohl counters from
`kotiki-metering-app-1`. Start `make up-kafka-observability` to collect both
sets of metrics. `make up-observability` also collects Gohl counters in HTTP mode.

```sh
make kafka-lag
make gohl-events
make kafka-lag PROMETHEUS_MINUTES=15
make gohl-events PROMETHEUS_MINUTES=15
```

The default uses Prometheus's instant query endpoint, `/api/v1/query`.
`PROMETHEUS_MINUTES` uses `/api/v1/query_range` with a five-second step and
returns timestamps in Unix seconds. For example, query the metering group
membership before and after stopping a bridge:

```sh
docker exec -i kotiki-app-1 python - --minutes 15 \
  'kafka_consumergroup_members{job="kotiki-kafka",consumergroup="kotiki-metering"}' \
  < load/prometheus.py
```

Pass any of these PromQL expressions as the query argument:

| What to check | PromQL |
| --- | --- |
| Pending placements by consumer group | `sum by (consumergroup) (kafka_consumergroup_lag{job="kotiki-kafka",topic="cat.placed"} >= 0)` |
| Pending placements by partition | `kafka_consumergroup_lag{job="kotiki-kafka",topic="cat.placed"} >= 0` |
| Number of active metering consumers | `kafka_consumergroup_members{job="kotiki-kafka",consumergroup="kotiki-metering"}` |
| Gohl written event counter | `sum(metering_events_written_total{job="gohl"})` |
| Gohl duplicate event counter | `sum(metering_events_duplicates_total{job="gohl"})` |

The lag queries skip partitions whose offset has never been committed.
To check an exact event count, subtract the written counter sampled before
the run from the counter sampled after lag returns to zero. Compare samples
from the same Gohl process.

## Results

Record the application and hub revisions, host architecture and available CPU
and memory with each run. Record the peak accepted connections, normal-reader
p50/p95/p99, refused connections, overflow fraction and whether a returning
reader needed a snapshot. Results are pending the first local run.

### HTTP and Kafka gameplay smoke comparison

Both runs used `BOT_PLAYERS=2 VIEWERS=4 BOT_SECONDS=10` on the same development
machine. Both committed 20 placements with zero cooldown responses and
delivered 80 field events across four viewers. Gohl's written event counter
increased from 1,998 to 2,018 during the HTTP run.

| Mode | Snapshot refreshes | Snapshot p50 | Snapshot p95 | Snapshot p99 |
| --- | ---: | ---: | ---: | ---: |
| HTTP | 83 | 12.1 ms | 24.6 ms | 25.8 ms |
| Kafka | 84 | 10.5 ms | 27.5 ms | 31.8 ms |

These short runs verify that both transports deliver updates at the tested
load. The latency values describe snapshot requests during those runs.

### SSE relay connection boundary

With two bots and a 15-second workload in HTTP mode, 100 viewers connected,
received 2,800 field events from 28 placements, and completed 2,328 snapshot
refreshes. Snapshot latency was 179.3 ms p50, 260.9 ms p95, and 286.7 ms p99.
With 101 viewers, startup failed with HTTP 503 from `/api/events/field`.
That boundary matches the shared HTTPX connection pool used by the SSE relay.
The Kafka run with 101 viewers returned the same HTTP 503. An earlier Kafka
run with 100 viewers opened the connections, but the hub joined its consumer
group after the viewers disconnected. The broker retained all 28 placements
and hub lag returned to zero. The Kafka startup check now waits for partition
assignment before returning.

### Kafka metering database outage

The outage run used two bots, four viewers, and a 15-second workload. The
game committed 28 placements, and the four viewers received 112 field events
and completed 116 snapshot refreshes. While the Gohl database was down, the
metering group's lag rose from 0 to 28 and the hub group's lag stayed at 0 in
the scraped samples. After recovery, the metering lag returned to 0 and Gohl's
written event counter increased from 1,866 to 1,894. The duplicate counter
stayed at 0.

### Kafka metering bridge rebalance

The 20-second run used two bots and four viewers. Kafka reported two members
in `kotiki-metering` before the second bridge stopped and one afterward. The
game committed 38 placements, and viewers received 152 field events. Gohl's
written event counter increased from 1,960 to 1,998, its duplicate counter
stayed at 0, and both groups had zero lag after the run.

### Kafka replay

A new consumer group read all 152 retained `cat.placed` events while the
stack was running. The earliest event was at 02:17:27 UTC and the latest at
05:02:06 UTC on December 21, 2026. Auto-commit was disabled for the replay.
