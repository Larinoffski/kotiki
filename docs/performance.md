# Local performance runs

The scenarios use the services in the development Compose project. Run them
one at a time to keep the results attributable to a single scenario.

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

## Results

Record the application and hub revisions, host architecture and available CPU
and memory with each run. Record the peak accepted connections, normal-reader
p50/p95/p99, refused connections, overflow fraction and whether a returning
reader needed a snapshot. Results are pending the first local run.
