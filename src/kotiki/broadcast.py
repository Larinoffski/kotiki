"""Publish game updates and open live streams on Kotiki Hub."""

import asyncio
import logging
from collections.abc import AsyncIterator, Mapping
from typing import Literal

import httpx

type BroadcastTopic = Literal["field", "leaderboard"]

logger = logging.getLogger(__name__)
PUBLISH_TIMEOUT_SECONDS = 1.0
STREAM_TIMEOUT = httpx.Timeout(5.0, read=25.0)
SSE_MEDIA_TYPE = "text/event-stream"


class BroadcastHub:
    """Keep short publishes independent of long-lived stream connections."""

    def __init__(self, base_url: str, token: str) -> None:
        self._publisher = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=PUBLISH_TIMEOUT_SECONDS,
        )
        self._streams = httpx.AsyncClient(base_url=base_url, timeout=STREAM_TIMEOUT)

    async def publish(
        self, topic: BroadcastTopic, data: Mapping[str, int | str]
    ) -> bool:
        """Report whether the hub accepted an update for a committed change."""
        try:
            async with asyncio.timeout(PUBLISH_TIMEOUT_SECONDS):
                response = await self._publisher.post(
                    "/v1/publish", json={"topic": topic, "data": dict(data)}
                )
        except TimeoutError, httpx.RequestError:
            logger.warning("broadcast publish unavailable topic=%s", topic)
            return False

        if response.status_code != 202:
            logger.warning(
                "broadcast publish rejected topic=%s status=%d",
                topic,
                response.status_code,
            )
            return False
        return True

    async def open_stream(
        self, topic: BroadcastTopic, last_event_id: str
    ) -> httpx.Response:
        """Forward an opaque resume cursor to the hub without attaching credentials."""
        headers = {"Accept": SSE_MEDIA_TYPE, "Accept-Encoding": "identity"}
        if last_event_id:
            headers["Last-Event-ID"] = last_event_id
        request = self._streams.build_request(
            "GET", "/v1/stream", params={"topic": topic}, headers=headers
        )
        return await self._streams.send(request, stream=True)

    async def aclose(self) -> None:
        """Release both HTTP pools on application shutdown."""
        try:
            await self._streams.aclose()
        finally:
            await self._publisher.aclose()


async def stream_events(upstream: httpx.Response) -> AsyncIterator[bytes]:
    """Relay complete SSE bytes and close the hub stream on exit."""
    try:
        async for chunk in upstream.aiter_raw():
            yield chunk
    except httpx.RequestError:
        logger.info("broadcast stream interrupted")
    finally:
        await upstream.aclose()
