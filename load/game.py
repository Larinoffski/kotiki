"""Run local gameplay with viewers following the real field stream."""

import argparse
import asyncio
import os
from dataclasses import dataclass, field
from statistics import quantiles
from time import monotonic

import httpx

from load.bots import GAME_URL, BotResult, run_players

VIEWER_START_TIMEOUT_SECONDS = 20
DRAIN_SECONDS = 1


@dataclass
class ViewerResult:
    field_events: int = 0
    snapshot_times: list[float] = field(default_factory=list)


async def read_events(
    response: httpx.Response, refresh: asyncio.Event, result: ViewerResult
) -> None:
    event_name = "message"
    has_data = False
    async for line in response.aiter_lines():
        if not line:
            if has_data and event_name in {"message", "snapshot-required"}:
                if event_name == "message":
                    result.field_events += 1
                refresh.set()
            event_name = "message"
            has_data = False
        elif line.startswith("event:"):
            event_name = line.removeprefix("event:").removeprefix(" ") or "message"
        elif line.startswith("data:"):
            has_data = True
    raise RuntimeError("A field stream closed during the run")


async def watch_field(
    client: httpx.AsyncClient, ready: asyncio.Event, result: ViewerResult
) -> None:
    refresh = asyncio.Event()
    async with client.stream(
        "GET",
        "/api/events/field",
        headers={"Accept": "text/event-stream", "Accept-Encoding": "identity"},
        timeout=httpx.Timeout(5.0, read=25.0),
    ) as stream:
        stream.raise_for_status()
        if stream.headers.get("Content-Type", "").split(";")[0] != "text/event-stream":
            raise RuntimeError("The game did not return an SSE field stream")

        async with asyncio.TaskGroup() as group:
            group.create_task(read_events(stream, refresh, result))
            refresh.set()
            while True:
                await refresh.wait()
                refresh.clear()
                started = monotonic()
                snapshot = await client.get("/api/field")
                snapshot.raise_for_status()
                if ready.is_set():
                    result.snapshot_times.append(monotonic() - started)
                ready.set()


async def run_game(
    client: httpx.AsyncClient, *, players: int, viewers: int, seconds: int
) -> tuple[list[BotResult], list[ViewerResult]]:
    ready = [asyncio.Event() for _ in range(viewers)]
    results = [ViewerResult() for _ in range(viewers)]
    async with asyncio.TaskGroup() as group:
        watchers = [
            group.create_task(watch_field(client, event, result))
            for event, result in zip(ready, results, strict=True)
        ]
        async with asyncio.timeout(VIEWER_START_TIMEOUT_SECONDS):
            await asyncio.gather(*(event.wait() for event in ready))
        bots = await run_players(players, seconds)
        await asyncio.sleep(DRAIN_SECONDS)
        for watcher in watchers:
            watcher.cancel()

    if not any(bot.placed for bot in bots):
        raise RuntimeError("No bot placements were committed")
    if not all(result.field_events and result.snapshot_times for result in results):
        raise RuntimeError(
            "Some viewers received no field update or completed no refresh"
        )
    return bots, results


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--players", type=int, default=8, metavar="1..128")
    parser.add_argument("--viewers", type=int, default=8, metavar="1..256")
    parser.add_argument("--seconds", type=int, default=30, metavar="1..300")
    args = parser.parse_args()
    if os.environ.get("APP_ENV") != "dev":
        parser.error("game load runs only in the development Compose environment")
    if not (1 <= args.players <= 128 and 1 <= args.viewers <= 256):
        parser.error("use 1–128 players and 1–256 viewers")
    if not 1 <= args.seconds <= 300:
        parser.error("use a duration of 1–300 seconds")

    limits = httpx.Limits(
        max_connections=2 * args.viewers, max_keepalive_connections=args.viewers
    )
    try:
        async with httpx.AsyncClient(
            base_url=GAME_URL, timeout=5.0, trust_env=False, limits=limits
        ) as client:
            bots, viewers = await run_game(
                client, players=args.players, viewers=args.viewers, seconds=args.seconds
            )
    except (ExceptionGroup, httpx.RequestError, RuntimeError, ValueError) as error:
        cause: BaseException = error
        while isinstance(cause, BaseExceptionGroup):
            cause = cause.exceptions[0]
        message = str(cause) or type(cause).__name__
        raise SystemExit(f"Game load failed: {message}") from None

    timings = [time * 1000 for viewer in viewers for time in viewer.snapshot_times]
    percentiles = quantiles(timings, n=100, method="inclusive")
    print(
        f"Players: {args.players}; placements: {sum(bot.placed for bot in bots)}; "
        f"cooldowns: {sum(bot.cooldowns for bot in bots)}"
    )
    print(
        f"Viewers: {len(viewers)}; "
        f"field events: {sum(viewer.field_events for viewer in viewers)}; "
        f"snapshot refreshes: {len(timings)}"
    )
    print(
        f"Snapshot latency: p50={percentiles[49]:.1f} ms, "
        f"p95={percentiles[94]:.1f} ms, p99={percentiles[98]:.1f} ms"
    )


if __name__ == "__main__":
    asyncio.run(main())
