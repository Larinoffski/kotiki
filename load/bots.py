"""Run bounded gameplay traffic against the local Kotiki Compose service."""

import argparse
import asyncio
import os
from asyncio import sleep
from dataclasses import dataclass
from secrets import randbelow
from time import monotonic
from uuid import uuid4

import httpx

GAME_URL = "http://app:8000"
MOVE_INTERVAL_SECONDS = 1.05
COLORS = {"red": "#ff595e", "blue": "#1982c4"}


@dataclass(frozen=True)
class BotResult:
    placed: int
    cooldowns: int
    placement_times: tuple[float, ...] = ()
    error: str | None = None


def describe_http_error(error: httpx.HTTPError) -> str:
    request = error.request
    detail = (
        f"HTTP {error.response.status_code}"
        if isinstance(error, httpx.HTTPStatusError)
        else type(error).__name__
    )
    return f"{request.method} {request.url.path}: {detail}"


async def play(
    client: httpx.AsyncClient,
    *,
    name: str,
    team: str,
    board_size: int,
    deadline: float,
) -> BotResult:
    """Play in one independent browser-like session until the deadline."""
    try:
        session = await client.post("/api/session", json={"name": name, "team": team})
        session.raise_for_status()
    except httpx.HTTPError as error:
        return BotResult(0, 0, error=describe_http_error(error))

    placed = 0
    cooldowns = 0
    placement_times: list[float] = []

    while monotonic() < deadline:
        started = monotonic()
        try:
            response = await client.post(
                "/api/cats",
                json={
                    "x": randbelow(board_size),
                    "y": randbelow(board_size),
                    "color": COLORS[team],
                },
            )
            if response.status_code != 429:
                response.raise_for_status()
        except httpx.HTTPError as error:
            return BotResult(
                placed, cooldowns, tuple(placement_times), describe_http_error(error)
            )

        placement_times.append(monotonic() - started)
        delay = MOVE_INTERVAL_SECONDS
        if response.status_code == 429:
            cooldowns += 1
            try:
                delay = max(delay, float(response.headers.get("Retry-After", "1")))
            except ValueError:
                pass
        else:
            placed += 1

        remaining = deadline - monotonic()
        if remaining > 0:
            await sleep(min(delay, remaining))

    return BotResult(placed, cooldowns, tuple(placement_times))


async def run_players(players: int, seconds: int) -> list[BotResult]:
    """Read the board size and run players with separate cookie jars."""
    async with httpx.AsyncClient(
        base_url=GAME_URL, timeout=5.0, trust_env=False
    ) as client:
        response = await client.get("/api/field")
        response.raise_for_status()
        board_size = response.json()["N"]
    if type(board_size) is not int or board_size < 1:
        raise ValueError("The game returned an invalid board size")

    deadline = monotonic() + seconds
    run_id = uuid4().hex[:10]

    async def run_player(index: int) -> BotResult:
        async with httpx.AsyncClient(
            base_url=GAME_URL, timeout=5.0, trust_env=False
        ) as client:
            return await play(
                client,
                name=f"bot-{run_id}-{index}",
                team="red" if index % 2 == 0 else "blue",
                board_size=board_size,
                deadline=deadline,
            )

    return await asyncio.gather(*(run_player(index) for index in range(players)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--players", type=int, default=8, metavar="1..128")
    parser.add_argument("--seconds", type=int, default=30, metavar="1..300")
    args = parser.parse_args()
    if os.environ.get("APP_ENV") != "dev":
        parser.error("bots run only in the development Compose environment")
    if not 1 <= args.players <= 128 or not 1 <= args.seconds <= 300:
        parser.error("use 1–128 players and a duration of 1–300 seconds")

    try:
        results = asyncio.run(run_players(args.players, args.seconds))
    except httpx.HTTPStatusError as error:
        raise SystemExit(
            f"Game API returned HTTP {error.response.status_code}"
        ) from None
    except httpx.RequestError:
        raise SystemExit("Could not reach the local game API") from None
    print(
        f"Players: {args.players}; placements: {sum(row.placed for row in results)}; "
        f"cooldowns: {sum(row.cooldowns for row in results)}"
    )
    if errors := sorted({row.error for row in results if row.error is not None}):
        raise SystemExit("Bot errors: " + ", ".join(errors))


if __name__ == "__main__":
    main()
