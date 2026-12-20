"""HTTP contracts for Kotiki Hub publishing and streaming."""

import asyncio
import json
from functools import partial
from secrets import token_urlsafe

import httpx
import pytest

from kotiki.broadcast import BroadcastHub
from kotiki.main import app

TOKEN = token_urlsafe(32)


def test_hub_uses_publish_token_and_relays_opaque_cursor(monkeypatch) -> None:
    async def run() -> None:
        requests: list[httpx.Request] = []
        original_client = httpx.AsyncClient

        def handle(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.method == "POST":
                return httpx.Response(202)
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                stream=httpx.ByteStream(b": connected\n\n"),
            )

        transport = httpx.MockTransport(handle)
        monkeypatch.setattr(
            httpx, "AsyncClient", partial(original_client, transport=transport)
        )

        hub = BroadcastHub("http://hub", TOKEN)
        try:
            assert await hub.publish("field", {"x": 12}) is True
            stream = await hub.open_stream("leaderboard", "generation:4")
            await stream.aclose()
        finally:
            await hub.aclose()

        publish, subscribe = requests
        assert publish.url.path == "/v1/publish"
        assert publish.headers["Authorization"] == f"Bearer {TOKEN}"
        assert json.loads(publish.content) == {"topic": "field", "data": {"x": 12}}
        assert subscribe.url.path == "/v1/stream"
        assert subscribe.url.params["topic"] == "leaderboard"
        assert subscribe.headers["Last-Event-ID"] == "generation:4"
        assert "Authorization" not in subscribe.headers

    asyncio.run(run())


@pytest.mark.parametrize("failure", ["transport", "rejection"])
def test_publish_failure_is_logged_without_raising(
    monkeypatch, caplog, failure
) -> None:
    async def run() -> None:
        original_client = httpx.AsyncClient

        def handle(request: httpx.Request) -> httpx.Response:
            if failure == "transport":
                raise httpx.ConnectError("unavailable", request=request)
            return httpx.Response(503)

        transport = httpx.MockTransport(handle)
        monkeypatch.setattr(
            httpx, "AsyncClient", partial(original_client, transport=transport)
        )

        hub = BroadcastHub("http://hub", TOKEN)
        try:
            assert await hub.publish("field", {}) is False
        finally:
            await hub.aclose()

    asyncio.run(run())
    assert "topic=field" in caplog.text
    assert TOKEN not in caplog.text


def test_lifespan_requires_complete_hub_configuration(monkeypatch) -> None:
    async def run() -> None:
        monkeypatch.setenv("HUB_URL", "http://hub")
        monkeypatch.delenv("HUB_PUBLISH_TOKEN", raising=False)
        with pytest.raises(ValueError, match="must be configured together"):
            async with app.router.lifespan_context(app):
                pass

        monkeypatch.setenv("HUB_PUBLISH_TOKEN", TOKEN)
        async with app.router.lifespan_context(app):
            assert isinstance(app.state.broadcast, BroadcastHub)

    asyncio.run(run())
