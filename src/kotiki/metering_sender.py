"""Deliver persisted metering events to the metering HTTP API."""

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from kotiki.models import outbox

BATCH_SIZE = 1000
REQUEST_TIMEOUT_SECONDS = 10.0
POLL_INTERVAL_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 60.0
logger = logging.getLogger(__name__)


class MeteringSender:
    """Poll and deliver outbox rows with at-least-once HTTP semantics."""

    def __init__(
        self,
        engine: AsyncEngine,
        base_url: str,
        token: str,
        *,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[], float] = random.random,
        on_delivered: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.engine = engine
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.client = client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS)
        self._owns_client = client is None
        self.sleep = sleep
        self.jitter = jitter
        self._on_delivered = on_delivered
        self._stopped = False

    async def deliver_pending_once(self) -> None:
        """Send all currently pending rows in bounded deterministic batches."""
        while not self._stopped:
            async with self.engine.begin() as connection:
                rows = [
                    dict(row)
                    for row in (
                        await connection.execute(
                            select(outbox)
                            .where(outbox.c.status == "pending")
                            .order_by(outbox.c.event_id)
                            .limit(BATCH_SIZE)
                        )
                    ).mappings()
                ]
            if not rows:
                return
            await self.deliver_batch(rows)

    async def deliver_batch(self, rows: Sequence[Mapping[str, Any]]) -> None:
        """Retry one stable payload until accepted or permanently rejected."""
        payload = {"events": [self._event_payload(row) for row in rows]}
        event_ids = [row["event_id"] for row in rows]
        attempt = 0
        while True:
            attempt += 1
            if not await self._record_attempt(event_ids):
                return
            retry_after: float | None = None
            try:
                response = await self.client.post(
                    f"{self.base_url}/v1/events",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.token}"},
                )
            except httpx.RequestError:
                pass
            else:
                if response.status_code == 200:
                    await self._set_status(event_ids, "sent")
                    if self._on_delivered is not None:
                        await self._on_delivered()
                    return
                if response.status_code == 400:
                    await self._set_status(event_ids, "failed")
                    logger.warning(
                        "metering batch rejected permanently status=%d batch_size=%d",
                        response.status_code,
                        len(event_ids),
                    )
                    return
                if 500 <= response.status_code <= 599:
                    retry_after = self._retry_after(response.headers)
                else:
                    self._stopped = True
                    logger.error(
                        "metering sender stopped after unexpected response "
                        "status=%d batch_size=%d",
                        response.status_code,
                        len(event_ids),
                    )
                    raise RuntimeError(
                        "metering sender stopped after unexpected response"
                    )
            delay = (
                retry_after
                if retry_after is not None
                else min(MAX_BACKOFF_SECONDS, 2 ** min(attempt - 1, 6) * self.jitter())
            )
            await self.sleep(delay)

    async def run(self) -> None:
        """Poll continuously until cancelled or stopped by a protocol error."""
        while not self._stopped:
            await self.deliver_pending_once()
            await self.sleep(POLL_INTERVAL_SECONDS)

    async def aclose(self) -> None:
        """Close the HTTP client when this sender owns it."""
        if self._owns_client:
            await self.client.aclose()

    async def _record_attempt(self, event_ids: list[object]) -> bool:
        async with self.engine.begin() as connection:
            result = await connection.execute(
                update(outbox)
                .where(outbox.c.event_id.in_(event_ids), outbox.c.status == "pending")
                .values(attempts=outbox.c.attempts + 1)
            )
        return result.rowcount == len(event_ids)

    async def _set_status(self, event_ids: list[object], status: str) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(
                update(outbox)
                .where(outbox.c.event_id.in_(event_ids), outbox.c.status == "pending")
                .values(status=status)
            )

    @staticmethod
    def _event_payload(row: Mapping[str, Any]) -> dict[str, Any]:
        event = dict(row)
        event.pop("status", None)
        event.pop("attempts", None)
        event["event_id"] = str(event["event_id"])
        occurred_at = event["occurred_at"]
        if isinstance(occurred_at, datetime):
            event["occurred_at"] = occurred_at.astimezone(UTC).isoformat()
        return event

    @staticmethod
    def _retry_after(headers: httpx.Headers) -> float | None:
        value = headers.get("Retry-After")
        if value is None:
            return None
        try:
            delay = float(value)
            return delay if delay > 0 else None
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(value)
            except TypeError, ValueError, OverflowError:
                return None
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)
            delay = (retry_at - datetime.now(UTC)).total_seconds()
            return delay if delay > 0 else None
