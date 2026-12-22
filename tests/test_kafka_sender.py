"""Delivery guarantees for the Kafka outbox."""

import asyncio
import json
from uuid import UUID

import pytest
from sqlalchemy import delete, insert, select

from kotiki import kafka_sender
from kotiki.main import app
from kotiki.metrics import GameMetrics
from kotiki.models import kafka_outbox


def test_kafka_sender_retries_the_same_event_after_a_missing_ack(monkeypatch) -> None:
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
            now = 0.0

            async def send(topic: str, key: bytes, value: bytes) -> None:
                nonlocal now
                attempts.append((topic, key, value))
                now += 0.25
                if len(attempts) == 1:
                    raise TimeoutError("Kafka acknowledgement timed out")

            try:
                metrics = GameMetrics(engine)
                sender = kafka_sender.KafkaSender(engine, send, metrics=metrics)
                monkeypatch.setattr(kafka_sender, "monotonic", lambda: now)
                pending_event = select(kafka_outbox.c.event_id).where(event_filter)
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

                exposition = await metrics.exposition()
                samples = {
                    sample: float(value)
                    for sample, value in (
                        line.split()
                        for line in exposition.splitlines()
                        if line and not line.startswith("#")
                    )
                }
                name = "kotiki_kafka_outbox_phase_seconds"
                phases = (
                    "db_acquire",
                    "db_select",
                    "kafka_ack",
                    "db_delete",
                    "db_commit",
                )
                for phase in phases:
                    assert samples[f'{name}_count{{phase="{phase}"}}'] == 1
                    elapsed = 0.25 if phase == "kafka_ack" else 0
                    assert samples[f'{name}_sum{{phase="{phase}"}}'] == elapsed
                assert samples[f'{name}_bucket{{phase="kafka_ack",le="0.1"}}'] == 0
                assert samples[f'{name}_bucket{{phase="kafka_ack",le="0.25"}}'] == 1
                assert samples[f'{name}_bucket{{phase="kafka_ack",le="+Inf"}}'] == 1
            finally:
                async with engine.begin() as connection:
                    await connection.execute(delete(kafka_outbox).where(event_filter))

    asyncio.run(run())
