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
make load-game BOT_PLAYERS=20 VIEWERS=200 BOT_SECONDS=15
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

## Results

Record the application and hub revisions, host architecture and available CPU
and memory with each run. Record the peak accepted connections, normal-reader
p50/p95/p99, refused connections, overflow fraction and whether a returning
reader needed a snapshot. Results are pending the first local run.
