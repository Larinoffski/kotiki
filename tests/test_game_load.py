"""Combined load waits for viewers and refreshes snapshots on field events."""

import asyncio
from collections.abc import AsyncIterator

import httpx

from load import game
from load.bots import BotResult


def test_viewers_subscribe_before_bots_and_coalesce_updates(monkeypatch) -> None:
    async def run() -> None:
        publish = asyncio.Event()
        refreshed = asyncio.Event()
        stream_closed = asyncio.Event()
        streams = 0
        snapshots = 0

        class FieldStream(httpx.AsyncByteStream):
            async def __aiter__(self) -> AsyncIterator[bytes]:
                yield b": heartbeat\n\n"
                await publish.wait()
                yield b"id: 1\ndata: {}\n\nevent: message\ndata: {}\n\n"
                await asyncio.Event().wait()

            async def aclose(self) -> None:
                stream_closed.set()

        def handle(request: httpx.Request) -> httpx.Response:
            nonlocal streams, snapshots
            if request.url.path == "/api/events/field":
                streams += 1
                return httpx.Response(
                    200,
                    headers={"Content-Type": "text/event-stream"},
                    stream=FieldStream(),
                )
            assert request.url.path == "/api/field"
            snapshots += 1
            if snapshots == 4:
                refreshed.set()
            return httpx.Response(200, json={"N": 64, "k": 1, "cats": []})

        async def run_players(players: int, seconds: int) -> list[BotResult]:
            assert (players, seconds) == (1, 1)
            assert (streams, snapshots) == (2, 2)
            publish.set()
            async with asyncio.timeout(2):
                await refreshed.wait()
            return [BotResult(placed=2, cooldowns=0)]

        monkeypatch.setattr(game, "run_players", run_players)
        monkeypatch.setattr(game, "DRAIN_SECONDS", 0)
        async with httpx.AsyncClient(
            base_url=game.GAME_URL, transport=httpx.MockTransport(handle)
        ) as client:
            bots, viewers = await game.run_game(client, players=1, viewers=2, seconds=1)

        assert stream_closed.is_set()
        assert bots == [BotResult(placed=2, cooldowns=0)]
        assert [viewer.field_events for viewer in viewers] == [2, 2]
        assert [len(viewer.snapshot_times) for viewer in viewers] == [1, 1]
        assert snapshots == 4

    asyncio.run(run())


def test_rejected_viewer_does_not_stop_the_run(monkeypatch) -> None:
    async def run() -> None:
        subscriptions = 0
        snapshots = 0

        class FieldStream(httpx.AsyncByteStream):
            async def __aiter__(self) -> AsyncIterator[bytes]:
                yield b": heartbeat\n\n"
                await asyncio.Event().wait()

        def handle(request: httpx.Request) -> httpx.Response:
            nonlocal subscriptions, snapshots
            if request.url.path == "/api/events/field":
                subscriptions += 1
                if subscriptions == 2:
                    return httpx.Response(503)
                return httpx.Response(
                    200,
                    headers={"Content-Type": "text/event-stream"},
                    stream=FieldStream(),
                )
            assert request.url.path == "/api/field"
            snapshots += 1
            return httpx.Response(200, json={"N": 64, "k": 1, "cats": []})

        async def run_players(players: int, seconds: int) -> list[BotResult]:
            assert (players, seconds) == (1, 1)
            assert (subscriptions, snapshots) == (2, 1)
            return [BotResult(placed=1, cooldowns=0)]

        monkeypatch.setattr(game, "run_players", run_players)
        monkeypatch.setattr(game, "DRAIN_SECONDS", 0)
        async with httpx.AsyncClient(
            base_url=game.GAME_URL, transport=httpx.MockTransport(handle)
        ) as client:
            bots, viewers = await game.run_game(client, players=1, viewers=2, seconds=1)

        assert bots == [BotResult(placed=1, cooldowns=0)]
        assert len(viewers) == 2
        assert sum(viewer.stream_opened for viewer in viewers) == 1
        assert sum(viewer.stream_disconnected for viewer in viewers) == 0
        assert [viewer.error for viewer in viewers if viewer.error] == [
            "GET /api/events/field: HTTP 503"
        ]

    asyncio.run(run())


def test_viewer_disconnect_is_reported_after_placements(monkeypatch) -> None:
    async def run() -> None:
        finish_stream = asyncio.Event()
        stream_closed = asyncio.Event()

        class FieldStream(httpx.AsyncByteStream):
            async def __aiter__(self) -> AsyncIterator[bytes]:
                yield b": heartbeat\n\n"
                await finish_stream.wait()
                yield b"data: {}\n\n"

            async def aclose(self) -> None:
                stream_closed.set()

        def handle(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/events/field":
                return httpx.Response(
                    200,
                    headers={"Content-Type": "text/event-stream"},
                    stream=FieldStream(),
                )
            assert request.url.path == "/api/field"
            return httpx.Response(200, json={"N": 64, "k": 1, "cats": []})

        async def run_players(players: int, seconds: int) -> list[BotResult]:
            finish_stream.set()
            async with asyncio.timeout(2):
                await stream_closed.wait()
            return [BotResult(placed=1, cooldowns=0)]

        monkeypatch.setattr(game, "run_players", run_players)
        monkeypatch.setattr(game, "DRAIN_SECONDS", 0)
        async with httpx.AsyncClient(
            base_url=game.GAME_URL, transport=httpx.MockTransport(handle)
        ) as client:
            bots, [viewer] = await game.run_game(
                client, players=1, viewers=1, seconds=1
            )

        assert bots == [BotResult(placed=1, cooldowns=0)]
        assert viewer.stream_opened
        assert viewer.stream_disconnected
        assert viewer.field_events == 1
        assert viewer.error == "GET /api/events/field: stream closed"

    asyncio.run(run())
