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

The runner attempts each `/api/events/field` connection and reads an initial
`/api/field` snapshot for each connected viewer before starting the bots. Real
placements trigger hub broadcasts. Viewers request snapshots in response and
coalesce events received during an in-flight refresh, as the browser does.
The console reports confirmed placements per configured second, cooldowns,
delivered field events, refresh counts, and p50, p95, and p99 request latency
for completed placements and cooldown responses, and for completed snapshot
refreshes. The initial snapshots are excluded from the refresh timings.
Use **Kotiki game**, **Kotiki Hub**, and **Gohl metering** to observe the run.

The game runner accepts bot and viewer counts above 128 and 256, respectively.
Use `VIEWERS=0` for a run with bots only. A viewer that fails to connect or
loses its stream does not interrupt the workload. The report counts requested,
opened, rejected, and disconnected streams, and groups request errors by method,
endpoint, and HTTP status or exception type. It exits with a nonzero status
after the report if there were errors, no placements were confirmed, or any
requested viewer received no field updates or completed no refreshes. A timed-out
placement may still have been committed by the server. Running `make bots` and
`make load` together exercises two concurrent workloads. The k6 readers still
receive synthetic `leaderboard` messages on their own topic.

### Repeatable capacity experiments

From the repository root, run a saved experiment against the running development
stack. Use the same transport and stack settings throughout a run.

| Command | Purpose and workload |
| --- | --- |
| `sh load/experiments/bot-capacity.sh` | Measure placement throughput and latency without SSE or viewer refreshes. Steps use 32, 64, 128, and 160 bots. [Script](../load/experiments/bot-capacity.sh) |
| `sh load/experiments/viewer-capacity.sh` | Measure the effect of connection and snapshot refresh load on reads and placements. Two bots generate updates for 20, 50, 80, and 100 SSE viewers. [Script](../load/experiments/viewer-capacity.sh) |
| `sh load/experiments/sse-connection-boundary.sh` | Check whether the application still accepts 100 streams and reports a partial refusal at 101. Two bots continue placing cats in both steps. At the observed limit, expect one HTTP 503 and a nonzero exit after the second report. [Script](../load/experiments/sse-connection-boundary.sh) |
| `sh load/experiments/mixed-capacity.sh` | Find where writes and live updates begin to degrade under combined load. The bot/viewer steps are 16/25, 32/50, 64/75, and 128/100. Compare placements per second, SSE deliveries, snapshot latency, and timeouts by route. [Script](../load/experiments/mixed-capacity.sh) |

Run `sh load/experiments/kafka-outbox-capacity.sh` on the Kafka stack to
measure 2, 4, 8, 12, and 16 bots with 25 SSE viewers. It waits for an empty
database outbox before each step and after the last step. Run the outbox
sampler alongside it to compare the peak queue size and oldest event age
for each step. The capacity script stops if the queue is still nonempty
after 60 checks spaced two seconds apart.
[Capacity script](../load/experiments/kafka-outbox-capacity.sh),
[Outbox sampler](../load/experiments/watch-kafka-outbox.sh).

Run `sh load/experiments/kafka-outbox-diagnostics.sh` on the Kafka stack
with Prometheus to repeat the 4- and 8-bot steps. The game runner reports
its process CPU time, including viewer startup and drain. The diagnostics
script saves the last five minutes of app process CPU and Kafka outbox phase
histograms to a Git-ignored `.log` file. Match the samples to the UTC step
timestamps. The `up` series identifies missing app scrapes.
[Diagnostics script](../load/experiments/kafka-outbox-diagnostics.sh).

`kotiki_kafka_outbox_phase_seconds` records connection acquisition, the
outbox SELECT, the Kafka acknowledgement wait, the DELETE, and the database
commit separately. It records only successfully committed publications and
excludes idle polls. Connection acquisition includes opening a new connection
if needed. The Kafka phase includes producer work and the application's wait
for the acknowledgement. `process_cpu_seconds_total` measures the app process,
which includes the sender. Compare its change over the measured interval with
the CPU time reported by the separate generator process.

The shared runner logs the UTC start and end of each 30-second step and
returns a nonzero status if any step fails. The placements remain on the development field, so field
occupancy can rise between steps. Each report prints the active transport.
Set `LOAD_TRANSPORT=http` or `LOAD_TRANSPORT=kafka` when invoking a script to
require that transport. Each step verifies the mode before it starts. Record
the initial field occupancy and results alongside the other measurements
below. [Shared runner](../load/experiments/run-series.sh),
[Make targets](../make/load.mk).

### Compare HTTP and Kafka

Run one stack at a time on the same machine. Use the same game settings,
player count, viewer count, and duration for both runs. Use the normal
development metering and hub settings. For the Kafka run, use a hub image
with Kafka consumer support.

| Mode | Start with monitoring | Run the combined workload |
| --- | --- | --- |
| HTTP | `make up-observability` | `make load-game-http BOT_PLAYERS=20 VIEWERS=80 BOT_SECONDS=30` |
| Kafka | `make up-kafka-observability` | `make load-game-kafka BOT_PLAYERS=20 VIEWERS=80 BOT_SECONDS=30` |

To compare the full mixed series, use the same initial field occupancy and run
the script once against each stack.

```sh
LOAD_TRANSPORT=http sh load/experiments/mixed-capacity.sh
LOAD_TRANSPORT=kafka sh load/experiments/mixed-capacity.sh
```

If switching from Kafka to HTTP, run `make stop-kafka-observability` and
`make stop-kafka` before starting the HTTP stack. Let each run's outbox or
consumer lag drain before switching modes. Report the test window, committed
moves per second, snapshot p95, delivered field events, and viewer failures.
Compare the metering outbox in HTTP mode with the consumer lag in Kafka mode.
**Kotiki Kafka** shows outstanding records by consumer group and partition.

If viewers receive fewer Kafka-backed updates than expected, sample the
database outbox while the experiment runs. In a separate terminal, run
`sh load/experiments/watch-kafka-outbox.sh` before starting the mixed series.
The script shows one status line per sample in the terminal and saves it in
a new Git-ignored `.log` file. Each line records UTC time, pending row count,
and age in seconds of the oldest event waiting for publication to Kafka.
After the load ends and the pending count returns to zero, stop the sampler
with Ctrl+C. Compare those samples with the consumer lag for records already
in the broker. [Outbox sampling script](../load/experiments/watch-kafka-outbox.sh).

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

In a 30-second repeat with two bots and the updated runner, the accepted
viewers remained connected and received one field event per confirmed
placement. The 101-viewer run finished its workload, printed its results,
and exited with status 1 after one `GET /api/events/field` returned HTTP 503.
The transport and initial field occupancy were not recorded for this repeat.

| Requested | Opened | Rejected | Placements | Field events | Snapshot refreshes | Placement p95 | Snapshot p95 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 100 | 100 | 0 | 41 | 4,100 | 2,074 | 582.4 ms | 1,703.3 ms |
| 101 | 100 | 1 | 42 | 4,200 | 2,089 | 561.8 ms | 1,693.0 ms |

### Bot capacity without SSE viewers

All four 30-second steps completed with zero cooldown responses and no
reported request errors. The runner reached 160 bots and confirmed 133.20
placements per second. Throughput was still rising at the final step. The
transport and initial field occupancy were not recorded for this series.

| Bots | Placements | Placements/s | Placement p50 | Placement p95 | Placement p99 |
| --- | --- | --- | --- | --- | --- |
| 32 | 864 | 28.80 | 59.0 ms | 121.6 ms | 134.5 ms |
| 64 | 1,728 | 57.60 | 29.0 ms | 155.4 ms | 195.3 ms |
| 128 | 3,272 | 109.07 | 19.0 ms | 184.0 ms | 368.1 ms |
| 160 | 3,996 | 133.20 | 14.4 ms | 187.4 ms | 408.7 ms |

### Viewer capacity with two bots

Both stacks opened every requested stream and kept it connected. At every
step, the viewer event count equaled confirmed placements multiplied by
open streams. Snapshot p95 rose from 554.2 to 1,935.1 ms in HTTP and from
523.6 to 1,874.1 ms in Kafka. Initial field occupancy was not recorded.

#### HTTP viewer results

| Viewers | Placements | Field events | Snapshot refreshes | Placement p95 | Snapshot p95 |
| --- | --- | --- | --- | --- | --- |
| 20 | 56 | 1,120 | 1,122 | 50.5 ms | 554.2 ms |
| 50 | 40 | 2,000 | 1,679 | 633.4 ms | 1,017.0 ms |
| 80 | 38 | 3,040 | 1,713 | 771.1 ms | 1,555.7 ms |
| 100 | 40 | 4,000 | 1,725 | 597.0 ms | 1,935.1 ms |

#### Kafka viewer results

| Viewers | Placements | Field events | Snapshot refreshes | Placement p95 | Snapshot p95 |
| --- | --- | --- | --- | --- | --- |
| 20 | 56 | 1,120 | 1,139 | 431.1 ms | 523.6 ms |
| 50 | 44 | 2,200 | 1,758 | 456.6 ms | 918.2 ms |
| 80 | 43 | 3,440 | 1,722 | 453.6 ms | 1,582.9 ms |
| 100 | 43 | 4,300 | 1,787 | 513.3 ms | 1,874.1 ms |

### Mixed bot and viewer capacity

The HTTP stack opened all requested streams and the runner reported zero stream
disconnects. At 32 bots and 50 viewers, the event count equaled one event
for every confirmed placement on every open stream. At 64/75, the count
was 65.6% of that reference even though the runner reported no request
errors. At 128/100, the count was 43.7% of the reference. The runner
reported 31 read timeouts on `GET /api/field`, 24 on `POST /api/cats`, and
one on `POST /api/session`. Initial field occupancy was not recorded. Event
counts describe deliveries observed by the runner.

#### HTTP mixed results

| Bots | Viewers | Placements | Placements/s | Field events | Snapshot refreshes | Placement p95 | Snapshot p95 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 16 | 25 | 307 | 10.23 | 7,675 | 1,513 | 684.3 ms | 604.3 ms |
| 32 | 50 | 571 | 19.03 | 28,550 | 1,448 | 924.0 ms | 1,191.3 ms |
| 64 | 75 | 940 | 31.33 | 46,275 | 1,298 | 1,518.2 ms | 2,065.8 ms |
| 128 | 100 | 1,139 | 37.97 | 49,826 | 1,273 | 3,578.4 ms | 3,862.0 ms |

#### Kafka mixed results

All requested streams opened with zero reported disconnects. At 16/25,
the viewer event count was 32.9% of confirmed placements multiplied by
opened streams. At 128/100 it was 9.9% of that reference, compared with
43.7% for HTTP. At that final step, Kafka confirmed 26.0% more placements
than HTTP and reported 23 read timeouts on `GET /api/field`, nine on
`POST /api/cats`, and three on `POST /api/session`. Initial field occupancy
was not recorded. In the available five-second Prometheus samples, hub lag
peaked at one record and metering lag at nine. Both returned to zero. The
runner did not log step timestamps, so these samples cannot be matched to
individual steps. The delivery counts cover the period when the runner was
listening.

| Bots | Viewers | Placements | Placements/s | Field events | Snapshot refreshes | Placement p95 | Snapshot p95 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 16 | 25 | 346 | 11.53 | 2,850 | 1,664 | 502.8 ms | 536.2 ms |
| 32 | 50 | 661 | 22.03 | 5,805 | 1,668 | 581.9 ms | 1,112.5 ms |
| 64 | 75 | 1,280 | 42.67 | 8,509 | 1,623 | 533.5 ms | 1,703.1 ms |
| 128 | 100 | 1,435 | 47.83 | 14,196 | 1,644 | 3,102.2 ms | 3,621.3 ms |

The Kafka repeat on 2026-12-21 reproduced the delivery gap. At 128/100,
the runner confirmed 1,448 placements and observed 10,797 field events.
It reported 21 read timeouts on `GET /api/field` and eight on
`POST /api/cats`. All requested streams opened, with zero reported
disconnects. The table shows each step's wall-clock interval, including
startup and drain. The outbox samples for this repeat were unavailable.

| UTC interval | Bots | Viewers | Placements | Placements/s | Field events | Snapshot refreshes | Placement p95 | Snapshot p95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 22:29:38–22:30:11 | 16 | 25 | 339 | 11.30 | 2,650 | 1,550 | 532.4 ms | 598.9 ms |
| 22:30:11–22:30:45 | 32 | 50 | 647 | 21.57 | 5,250 | 1,573 | 612.7 ms | 1,201.1 ms |
| 22:30:45–22:31:21 | 64 | 75 | 1,220 | 40.67 | 7,517 | 1,481 | 644.8 ms | 1,917.4 ms |
| 22:31:21–22:32:00 | 128 | 100 | 1,448 | 48.27 | 10,797 | 1,560 | 3,477.7 ms | 4,045.8 ms |

#### Kafka outbox under mixed load

A later mixed repeat on 2026-12-21 sampled the database outbox every two
seconds. It started empty at 22:41:39 UTC. At 22:44:05 UTC, both queue size
and oldest event age reached their sampled peaks: 2,892 rows and 94.13
seconds. The queue first returned to zero at 22:44:15 UTC, about ten
seconds after the last step finished.

| UTC interval | Bots | Viewers | Confirmed placements | Field events | Peak outbox rows | Oldest event at peak, s |
| --- | --- | --- | --- | --- | --- | --- |
| 22:41:43–22:42:16 | 16 | 25 | 336 | 2,625 | 234 | 21.29 |
| 22:42:16–22:42:50 | 32 | 50 | 645 | 5,460 | 632 | 30.60 |
| 22:42:50–22:43:26 | 64 | 75 | 1,213 | 7,367 | 1,745 | 60.38 |
| 22:43:26–22:44:05 | 128 | 100 | 1,262 | 11,881 | 2,892 | 94.13 |

The queue grew during the first step, starting from zero. Later steps
inherited pending rows from earlier ones. At the final step, the runner
reported 24 read timeouts on `GET /api/field`, 23 on `POST /api/cats`,
and two on `POST /api/session`. All 100 SSE streams opened and no stream
disconnects were reported.

The outbox measures a queue upstream of the broker, so this run confirms
that placements can accumulate before publication to Kafka. The separate
consumer lag samples from the preceding run measure a later part of the
delivery path. The sender in `src/kotiki/kafka_sender.py` reads one row,
waits for a broker acknowledgement, then deletes the row in the same
database transaction. The outbox samples alone do not attribute the delay
to database acquisition, broker acknowledgement, or application scheduling.

#### Kafka outbox capacity with 25 viewers

On 2026-12-21, five 30-second workloads started with empty outboxes and
connected all 25 viewers, with zero reported stream disconnects or request
errors. The 2- and 4-bot steps each delivered one field event per confirmed
placement to every viewer. At eight bots, the queue began to accumulate and
the viewers observed 64.9% of confirmed placements multiplied by the number
of open streams. The first observed sustained accumulation under these
conditions occurred between the tested steps at four and eight bots.

| UTC interval | Bots | Placements | Placements/s | Field events | Peak outbox rows | Outbox rows at step finish | Oldest event at step finish, s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 23:22:45–23:23:18 | 2 | 48 | 1.60 | 1,200 | 2 | 0 | — |
| 23:23:18–23:23:51 | 4 | 89 | 2.97 | 2,225 | 4 | 0 | — |
| 23:23:51–23:24:24 | 8 | 171 | 5.70 | 2,775 | 64 | 59 | 11.45 |
| 23:24:26–23:24:59 | 12 | 254 | 8.47 | 2,575 | 155 | 150 | 19.28 |
| 23:25:01–23:25:34 | 16 | 337 | 11.23 | 2,650 | 232 | 231 | 22.31 |

The separate sampler supplied the peaks from its two-second samples. The
capacity script supplied the immediate post-step values. The first empty
checks after the 8-, 12-, and 16-bot steps came two, two, and three seconds
after their finish timestamps, respectively.

#### Kafka sender timing at the delivery boundary

A repeat from 23:59:30 UTC on 2026-12-21 to 00:00:36 UTC on 2026-12-22
held the viewer count at 25. Four bots confirmed 96 placements and viewers
observed all 2,400 expected events. Eight bots confirmed 173 placements and
viewers observed 2,900 of 4,325 expected events (67.1%). The outbox peaked
at four and 60 rows, respectively. After the eight-bot step the immediate
check found 57 rows, and the next check two seconds later found zero.

The table gives the Prometheus histogram bucket containing the observed
p95 for each phase. It uses counter differences from 23:59:38 to 00:00:03
UTC for four bots (76 successful rows) and 00:00:08 to 00:00:33 UTC for
eight bots (92 successful rows). Each sample window is 25 seconds long.

| Measurement | 4 bots | 8 bots |
| --- | ---: | ---: |
| App CPU seconds in the 25-second sample window | 16.58 | 22.52 |
| Generator CPU seconds across its full step | 2.352 over 32.040 s | 3.350 over 32.362 s |
| PostgreSQL connection acquisition p95 | ≤1 ms | ≤1 ms |
| Outbox SELECT p95 | 1–5 ms | 50–100 ms |
| Kafka acknowledgement p95 | 1–5 ms | 100–250 ms |
| Outbox DELETE p95 | 5–10 ms | 50–100 ms |
| PostgreSQL commit p95 | 5–10 ms | 50–100 ms |

The largest measured increase was in the Kafka acknowledgement phase.
This duration includes the producer and the application's scheduling time.
PostgreSQL operations also slowed while connection acquisition stayed
within the first histogram bucket. App CPU rose from 66% to 90% of one
logical core in the samples. These observations leave broker-side latency
and application scheduling as separate possibilities.

### High-load comparison

Both modes were given 128 bots, 100 viewers, and a 30-second run window.
Kafka completed the run and committed 2,575 placements. HTTP reached 516
committed placements before the runner stopped on a read timeout. The HTTP
run ended before its snapshot latency summary.

For this workload, Kafka sustained placement writes through the full burst.
Its viewers received 13,400 field events while connected, and the hub processed
much of the backlog after they disconnected. The HTTP hub recorded 45,300 SSE
deliveries before the run stopped. Evaluate live-update resilience separately
using end-to-end delivery latency and the number of updates received within
the same observation window.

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
