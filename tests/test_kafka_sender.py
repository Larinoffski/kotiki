"""Delivery guarantees for the Kafka outbox."""

import asyncio
import json
from uuid import UUID

import pytest
from sqlalchemy import delete, insert, select

from kotiki.main import app
from kotiki.models import kafka_outbox


def test_kafka_sender_retries_the_same_event_after_a_missing_ack() -> None:
    from kotiki.kafka_sender import KafkaSender

    async def run() -> None:
        async with app.router.lifespan_context(app):
            engine = app.state.engine
            event_id = UUID(int=0)
            event_filter = kafka_outbox.c.event_id == event_id
            payload = {"event_id": str(event_id), "team": "red", "x": 1, "y": 2}
            async with engine.begin() as connection:
                await connection.execute(delete(kafka_outbox).where(event_filter))
                await connection.execute(
                    insert(kafka_outbox).values(
                        event_id=event_id,
                        topic="cat.placed",
                        partition_key="red",
                        payload=payload,
                    )
                )

            attempts: list[tuple[str, bytes, bytes]] = []

            async def send(topic: str, key: bytes, value: bytes) -> None:
                attempts.append((topic, key, value))
                if len(attempts) == 1:
                    raise TimeoutError("Kafka acknowledgement timed out")

            sender = KafkaSender(engine, send)
            pending_event = select(kafka_outbox.c.event_id).where(event_filter)
            try:
                with pytest.raises(TimeoutError, match="acknowledgement timed out"):
                    await sender.publish_next()
                async with engine.connect() as connection:
                    assert await connection.scalar(pending_event) == event_id

                assert await sender.publish_next() is True
                async with engine.connect() as connection:
                    assert await connection.scalar(pending_event) is None

                assert len(attempts) == 2
                assert attempts[0] == attempts[1]
                topic, key, value = attempts[1]
                assert (topic, key) == ("cat.placed", b"red")
                assert json.loads(value) == payload
            finally:
                async with engine.begin() as connection:
                    await connection.execute(delete(kafka_outbox).where(event_filter))

    asyncio.run(run())
