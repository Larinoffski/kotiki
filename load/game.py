"""Run local gameplay with viewers following the real field stream."""

import argparse
import asyncio
import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from statistics import quantiles
from time import monotonic, process_time

import httpx

from load.bots import GAME_URL, BotResult, describe_http_error, run_players

VIEWER_START_TIMEOUT_SECONDS = 20
DRAIN_SECONDS = 1


@dataclass
class ViewerResult:
    stream_opened: bool = False
    stream_rejected: bool = False
    stream_disconnected: bool = False
    field_events: int = 0
    snapshot_times: list[float] = field(default_factory=list)
    error: str | None = None


async def read_events(
    response: httpx.Response, refresh: asyncio.Event, result: ViewerResult
) -> None:
    event_name = "message"
    has_data = False
    try:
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
    except httpx.HTTPError as error:
        result.error = describe_http_error(error)
    else:
        result.error = "GET /api/events/field: stream closed"
    result.stream_disconnected = True
    refresh.set()


async def watch_field(
    client: httpx.AsyncClient, ready: asyncio.Event, result: ViewerResult
) -> None:
    refresh = asyncio.Event()
    try:
        async with client.stream(
            "GET",
            "/api/events/field",
            headers={"Accept": "text/event-stream", "Accept-Encoding": "identity"},
            timeout=httpx.Timeout(5.0, read=25.0),
        ) as stream:
            stream.raise_for_status()
            content_type = stream.headers.get("Content-Type", "").split(";")[0]
            if content_type != "text/event-stream":
                result.stream_rejected = True
                result.error = "GET /api/events/field: expected text/event-stream"
                return
            result.stream_opened = True

            async with asyncio.TaskGroup() as group:
                reader = group.create_task(read_events(stream, refresh, result))
                refresh.set()
                try:
                    while not result.stream_disconnected:
                        await refresh.wait()
                        if result.stream_disconnected:
                            break
                        refresh.clear()
                        started = monotonic()
                        snapshot = await client.get("/api/field")
                        snapshot.raise_for_status()
                        if ready.is_set():
                            result.snapshot_times.append(monotonic() - started)
                        ready.set()
                except httpx.HTTPError as error:
                    result.error = describe_http_error(error)
                finally:
                    reader.cancel()
    except httpx.HTTPError as error:
        result.stream_rejected = isinstance(error, httpx.HTTPStatusError)
        result.error = describe_http_error(error)
    finally:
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
        try:
            async with asyncio.timeout(VIEWER_START_TIMEOUT_SECONDS):
                await asyncio.gather(*(event.wait() for event in ready))
        except TimeoutError:
            for event, watcher, result in zip(ready, watchers, results, strict=True):
                if not event.is_set():
                    path = "/api/field" if result.stream_opened else "/api/events/field"
                    result.error = f"GET {path}: viewer startup timed out"
                    watcher.cancel()
        try:
            bots = await run_players(players, seconds)
        except httpx.HTTPError as error:
            bots = [BotResult(0, 0, error=describe_http_error(error))]
        await asyncio.sleep(DRAIN_SECONDS)
        for watcher in watchers:
            watcher.cancel()

    return bots, results


def print_latency(label: str, timings: list[float]) -> None:
    if not timings:
        print(f"{label} latency: no samples")
        return
    percentiles = quantiles(timings, n=100, method="inclusive")
    print(
        f"{label} latency: p50={percentiles[49] * 1000:.1f} ms, "
        f"p95={percentiles[94] * 1000:.1f} ms, p99={percentiles[98] * 1000:.1f} ms"
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--players", type=int, default=8)
    parser.add_argument("--viewers", type=int, default=8)
    parser.add_argument("--seconds", type=int, default=30, metavar="1..300")
    args = parser.parse_args()
    if os.environ.get("APP_ENV") != "dev":
        parser.error("game load runs only in the development Compose environment")
    if args.players < 1 or args.viewers < 0:
        parser.error("use at least one player and a nonnegative viewer count")
    if not 1 <= args.seconds <= 300:
        parser.error("use a duration of 1–300 seconds")

    limits = httpx.Limits(
        max_connections=max(1, 2 * args.viewers), max_keepalive_connections=args.viewers
    )
    started = monotonic()
    cpu_started = process_time()
    try:
        async with httpx.AsyncClient(
            base_url=GAME_URL, timeout=5.0, trust_env=False, limits=limits
        ) as client:
            bots, viewers = await run_game(
                client, players=args.players, viewers=args.viewers, seconds=args.seconds
            )
    except (ExceptionGroup, RuntimeError, ValueError) as error:
        cause: BaseException = error
        while isinstance(cause, BaseExceptionGroup):
            cause = cause.exceptions[0]
        message = str(cause) or type(cause).__name__
        raise SystemExit(f"Game load failed: {message}") from None

    cpu_seconds = process_time() - cpu_started
    wall_seconds = monotonic() - started
    placements = sum(bot.placed for bot in bots)
    print(
        f"Players: {args.players}; placements: {placements}; "
        f"placements/s over {args.seconds}s: {placements / args.seconds:.2f}; "
        f"cooldowns: {sum(bot.cooldowns for bot in bots)}"
    )
    print(f"Generator CPU: {cpu_seconds:.3f} s over {wall_seconds:.3f} s wall time")
    print_latency("Placement", [time for bot in bots for time in bot.placement_times])
    opened = sum(viewer.stream_opened for viewer in viewers)
    rejected = sum(viewer.stream_rejected for viewer in viewers)
    print(
        f"Viewers requested: {args.viewers}; opened: {opened}; rejected: {rejected}; "
        f"other connection failures: {args.viewers - opened - rejected}; "
        f"disconnected: {sum(viewer.stream_disconnected for viewer in viewers)}"
    )
    timings = [time for viewer in viewers for time in viewer.snapshot_times]
    print(
        f"Field events: {sum(viewer.field_events for viewer in viewers)}; "
        f"snapshot refreshes: {len(timings)}"
    )
    print_latency("Snapshot", timings)
    errors = Counter(bot.error for bot in bots if bot.error is not None)
    errors.update(viewer.error for viewer in viewers if viewer.error is not None)
    for message, count in sorted(errors.items()):
        print(f"{count} × {message}")
    if (
        not placements
        or errors
        or any(
            not (viewer.field_events and viewer.snapshot_times) for viewer in viewers
        )
    ):
        sys.stdout.flush()
        raise SystemExit("Game load did not meet the gameplay or viewer checks")


if __name__ == "__main__":
    asyncio.run(main())
