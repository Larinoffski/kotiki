import { check, sleep } from "k6";
import http from "k6/http";
import { Counter, Trend } from "k6/metrics";
import sse from "k6/x/sse";

const PUBLISH_URL = "http://hub:8080/v1/publish";
const STREAM_URL = "http://hub:8080/v1/stream?topic=leaderboard";
const SNAPSHOT_URL = "http://app:8000/api/leaderboard?period=hour";
const PROFILES = {
  smoke: { seconds: 12, eventsPerSecond: 2, readers: 4 },
  capacity: {
    seconds: 90,
    eventsPerSecond: 5,
    stages: [
      { duration: "10s", target: 32 },
      { duration: "15s", target: 32 },
      { duration: "10s", target: 128 },
      { duration: "15s", target: 128 },
      { duration: "10s", target: 272 },
      { duration: "20s", target: 272 },
      { duration: "10s", target: 0 },
    ],
  },
  baseline: { seconds: 60, eventsPerSecond: 16, readers: 8, largeEvents: true },
  slow: { seconds: 60, eventsPerSecond: 16, readers: 8, largeEvents: true, slowReader: true },
};

const profileName = __ENV.LOAD_SCENARIO || "smoke";
const profile = PROFILES[profileName];
if (
  __ENV.APP_ENV !== "dev" ||
  !Object.prototype.hasOwnProperty.call(PROFILES, profileName)
) {
  throw new Error("Use the development stack and smoke, capacity, baseline, or slow.");
}

const streamAccepted = new Counter("hub_connections_accepted");
const streamLimited = new Counter("hub_connections_limited");
const streamFailed = new Counter("hub_connections_failed");
const normalEvents = new Counter("hub_normal_events");
const resyncSnapshots = new Counter("hub_resync_snapshots");
const deliverySeconds = new Trend("hub_delivery_seconds");
const syntheticPadding = profile.largeEvents ? " ".repeat(12 * 1024) : "";

const normalReaders = profile.stages
  ? {
      executor: "ramping-vus",
      exec: "readNormally",
      startVUs: 0,
      stages: profile.stages,
      gracefulRampDown: "1s",
      gracefulStop: "1s",
    }
  : {
      executor: "constant-vus",
      exec: "readNormally",
      vus: profile.readers,
      duration: `${profile.seconds}s`,
      gracefulStop: "1s",
    };

export const options = {
  tags: { load_profile: profileName },
  summaryTrendStats: ["p(50)", "p(95)", "p(99)"],
  thresholds: {
    checks: ["rate==1"],
    hub_normal_events: ["count>0"],
    "hub_delivery_seconds{reader:normal}": ["min>=0"],
  },
  scenarios: {
    publisher: {
      executor: "constant-arrival-rate",
      exec: "publish",
      startTime: "2s",
      duration: `${profile.seconds - 2}s`,
      rate: profile.eventsPerSecond,
      timeUnit: "1s",
      preAllocatedVUs: 4,
      maxVUs: 8,
      gracefulStop: "1s",
    },
    normal_readers: normalReaders,
    ...(profile.slowReader
      ? {
          slow_reader: {
            executor: "constant-vus",
            exec: "readSlowly",
            vus: 1,
            duration: `${profile.seconds}s`,
            gracefulStop: "1s",
          },
        }
      : {}),
  },
};

export function setup() {
  if (!__ENV.HUB_PUBLISH_TOKEN) {
    throw new Error("HUB_PUBLISH_TOKEN must be configured for the local hub.");
  }
  return { id: String(Date.now()) };
}

export function publish(run) {
  const response = http.post(
    PUBLISH_URL,
    JSON.stringify({
      topic: "leaderboard",
      data: { run: run.id, sentAt: Date.now(), padding: syntheticPadding },
    }),
    {
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${__ENV.HUB_PUBLISH_TOKEN}`,
      },
      redirects: 0,
      timeout: "2s",
    },
  );
  check(response, { "hub accepted publication": (result) => result.status === 202 });
}

let cursor = "";
let slowReaderStarted = false;

function readStream(run, reader, slow) {
  const tags = { reader };
  const resuming = cursor !== "";
  const headers = resuming ? { "Last-Event-ID": cursor } : {};
  let accepted = false;

  const response = sse.open(
    STREAM_URL,
    { headers, tags, timeout: slow ? "27s" : "120s" },
    (client) => {
      client.on("error", () => client.close());
      client.on("event", (event) => {
        if (event.name !== "snapshot-required" && event.name !== "message") return;

        if (!accepted) {
          streamAccepted.add(1, tags);
          accepted = true;
        }
        cursor = event.id;

        if (event.name === "snapshot-required") {
          if (resuming) resyncSnapshots.add(1, tags);
          if (resuming && reader === "recovering") {
            const snapshot = http.get(SNAPSHOT_URL, { redirects: 0, timeout: "2s" });
            check(snapshot, { "recovered reader fetched snapshot": (result) => result.status === 200 });
          }
          return;
        }

        const message = JSON.parse(event.data);
        if (message.run !== run.id) return;
        deliverySeconds.add((Date.now() - message.sentAt) / 1000, tags);
        if (reader === "normal") normalEvents.add(1);
        if (slow) sleep(1);
      });
    },
  );

  if (response.status === 503) {
    streamLimited.add(1, tags);
    sleep(Math.max(1, Number(response.headers["Retry-After"]) || 1));
  } else if (response.status !== 200) {
    streamFailed.add(1, tags);
    sleep(1);
  }
}

export function readNormally(run) {
  readStream(run, "normal", false);
}

export function readSlowly(run) {
  const slow = !slowReaderStarted;
  slowReaderStarted = true;
  readStream(run, slow ? "slow" : "recovering", slow);
}
