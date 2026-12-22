"""The game load client uses independent sessions and respects cooldowns."""

import asyncio
import json

import httpx

from load import bots


def test_player_joins_once_and_reuses_its_session(monkeypatch) -> None:
    async def run() -> None:
        now = 10.0
        requests: list[httpx.Request] = []

        async def sleep(seconds: float) -> None:
            nonlocal now
            now += seconds

        def handle(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.url.path == "/api/session":
                assert json.loads(request.content) == {"name": "bot-1", "team": "red"}
                return httpx.Response(
                    201, headers={"Set-Cookie": "kotiki_session=fixture; Path=/api"}
                )
            assert request.url.path == "/api/cats"
            assert request.headers["Cookie"] == "kotiki_session=fixture"
            placement = json.loads(request.content)
            assert 0 <= placement["x"] < 8
            assert 0 <= placement["y"] < 8
            assert placement["color"] == "#ff595e"
            return httpx.Response(200)

        monkeypatch.setattr(bots, "monotonic", lambda: now)
        monkeypatch.setattr(bots, "sleep", sleep)
        async with httpx.AsyncClient(
            base_url="http://app:8000", transport=httpx.MockTransport(handle)
        ) as client:
            result = await bots.play(
                client, name="bot-1", team="red", board_size=8, deadline=11.5
            )

        assert [request.url.path for request in requests] == [
            "/api/session",
            "/api/cats",
            "/api/cats",
        ]
        assert result.placed == 2
        assert result.cooldowns == 0

    asyncio.run(run())


def test_player_honors_retry_after_on_cooldown(monkeypatch) -> None:
    async def run() -> None:
        now = 10.0
        attempts: list[float] = []

        async def sleep(seconds: float) -> None:
            nonlocal now
            now += seconds

        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/session":
                return httpx.Response(201)
            attempts.append(now)
            if len(attempts) == 1:
                return httpx.Response(429, headers={"Retry-After": "2"})
            return httpx.Response(200)

        monkeypatch.setattr(bots, "monotonic", lambda: now)
        monkeypatch.setattr(bots, "sleep", sleep)
        async with httpx.AsyncClient(
            base_url="http://app:8000", transport=httpx.MockTransport(handle)
        ) as client:
            result = await bots.play(
                client, name="bot-2", team="blue", board_size=8, deadline=12.5
            )

        assert attempts == [10.0, 12.0]
        assert result.cooldowns == 1
        assert result.placed == 1

    asyncio.run(run())


def test_placement_timeout_keeps_prior_results(monkeypatch) -> None:
    async def run() -> None:
        now = 10.0
        attempts = 0

        async def sleep(seconds: float) -> None:
            nonlocal now
            now += seconds

        def handle(request: httpx.Request) -> httpx.Response:
            nonlocal attempts, now
            if request.url.path == "/api/session":
                return httpx.Response(201)
            assert request.url.path == "/api/cats"
            attempts += 1
            now += 0.25
            if attempts == 2:
                raise httpx.ReadTimeout("Placement timed out", request=request)
            return httpx.Response(200)

        monkeypatch.setattr(bots, "monotonic", lambda: now)
        monkeypatch.setattr(bots, "sleep", sleep)
        async with httpx.AsyncClient(
            base_url=bots.GAME_URL, transport=httpx.MockTransport(handle)
        ) as client:
            result = await bots.play(
                client, name="bot-3", team="blue", board_size=8, deadline=14.0
            )

        assert result == bots.BotResult(
            placed=1,
            cooldowns=0,
            placement_times=(0.25,),
            error="POST /api/cats: ReadTimeout",
        )

    asyncio.run(run())
