"""Deliver committed placement events to Kafka."""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from time import monotonic

from aiokafka import AIOKafkaProducer  # type: ignore[import-untyped]
from aiokafka.errors import KafkaError  # type: ignore[import-untyped]
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from kotiki.metrics import GameMetrics
from kotiki.models import kafka_outbox

logger = logging.getLogger(__name__)


def create_kafka_producer(bootstrap_servers: str) -> AIOKafkaProducer:
    """Create a producer with bounded requests and broker acknowledgements."""
    return AIOKafkaProducer(
        bootstrap_servers=bootstrap_servers,
        acks="all",
        request_timeout_ms=5000,
    )


@asynccontextmanager
async def kafka_publisher(
    engine: AsyncEngine,
    bootstrap_servers: str,
    create_producer: Callable[[str], AIOKafkaProducer],
    *,
    metrics: GameMetrics | None = None,
) -> AsyncGenerator[None]:
    """Run outbox delivery for the lifetime of the application."""
    producer = create_producer(bootstrap_servers)

    async def send(topic: str, key: bytes, value: bytes) -> None:
        await producer.send_and_wait(topic, value, key=key)

    try:
        await producer.start()
        sender = KafkaSender(engine, send, metrics=metrics)
        task = asyncio.create_task(sender.run(), name="kafka-outbox-sender")
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    finally:
        await producer.stop()


class KafkaSender:
    """Publish queued records with at-least-once delivery."""

    def __init__(
        self,
        engine: AsyncEngine,
        send: Callable[[str, bytes, bytes], Awaitable[None]],
        *,
        metrics: GameMetrics | None = None,
    ) -> None:
        self.engine = engine
        self.send = send
        self.metrics = metrics

    async def run(self) -> None:
        """Poll the outbox and retry when Kafka or PostgreSQL is unavailable."""
        while True:
            try:
                if await self.publish_next():
                    continue
            except (KafkaError, SQLAlchemyError, TimeoutError) as error:
                logger.warning("Kafka outbox publish failed: %s", type(error).__name__)
            await asyncio.sleep(1)

    async def publish_next(self) -> bool:
        """Delete one row after the broker acknowledges it."""
        started = monotonic()
        async with self.engine.connect() as connection:
            acquired = monotonic()
            async with connection.begin():
                select_started = monotonic()
                row = (
                    await connection.execute(
                        select(kafka_outbox)
                        .order_by(kafka_outbox.c.event_id)
                        .limit(1)
                        .with_for_update()
                    )
                ).one_or_none()
                selected = monotonic()
                if row is None:
                    return False

                key = row.partition_key.encode()
                value = json.dumps(row.payload, separators=(",", ":")).encode()
                ack_started = monotonic()
                await self.send(row.topic, key, value)
                acknowledged = monotonic()
                await connection.execute(
                    delete(kafka_outbox).where(kafka_outbox.c.event_id == row.event_id)
                )
                deleted = monotonic()
            committed = monotonic()
        if self.metrics is not None:
            self.metrics.record_kafka_outbox_publish(
                {
                    "db_acquire": acquired - started,
                    "db_select": selected - select_started,
                    "kafka_ack": acknowledged - ack_started,
                    "db_delete": deleted - acknowledged,
                    "db_commit": committed - deleted,
                }
            )
        return True
