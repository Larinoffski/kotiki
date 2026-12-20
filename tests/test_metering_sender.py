"""HTTP delivery behavior for the metering outbox sender."""

import asyncio
import json
from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest
from sqlalchemy import delete, insert, select, update

from kotiki.main import app
from kotiki.metering_sender import MeteringSender
from kotiki.models import outbox


def event(event_id: int) -> dict[str, object]:
    return {
        "event_id": UUID(int=event_id),
        "tenant_id": "kotiki",
        "subject_id": "subject-pseudonym",
        "meter": "cats_placed",
        "quantity": 1,
        "occurred_at": datetime(2026, 1, 1, tzinfo=UTC),
    }


async def seed_events(engine, count: int) -> list[dict[str, object]]:
    rows = [event(index + 1) for index in range(count)]
    async with engine.begin() as connection:
        await connection.execute(delete(outbox))
        await connection.execute(insert(outbox), rows)
    return rows


async def read_events(engine) -> list[dict[str, object]]:
    async with engine.connect() as connection:
        result = await connection.execute(select(outbox))
        return [dict(row) for row in result.mappings()]


def test_sender_posts_batches_of_at_most_one_thousand_in_event_id_order() -> None:
    async def run() -> None:
        async with app.router.lifespan_context(app):
            engine = app.state.engine
            rows = await seed_events(engine, 1001)
            sent: list[list[str]] = []

            def handler(request: httpx.Request) -> httpx.Response:
                payload = json.loads(request.read())
                assert request.url.path == "/v1/events"
                assert isinstance(payload, dict)
                assert isinstance(payload["events"], list)
                assert isinstance(payload["events"][0]["event_id"], str)
                sent.append([event["event_id"] for event in payload["events"]])
                return httpx.Response(200)

            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            sender = MeteringSender(engine, "http://metering", "secret", client=client)
            await sender.deliver_pending_once()
            assert [len(batch) for batch in sent] == [1000, 1]
            assert [UUID(event_id) for batch in sent for event_id in batch] == [
                row["event_id"] for row in rows
            ]
            assert all(row["status"] == "sent" for row in await read_events(engine))
            await client.aclose()

    asyncio.run(run())


def test_sender_does_not_resend_sent_or_failed_rows() -> None:
    async def run() -> None:
        async with app.router.lifespan_context(app):
            engine = app.state.engine
            await seed_events(engine, 2)
            async with engine.begin() as connection:
                await connection.execute(
                    update(outbox)
                    .where(outbox.c.event_id == UUID(int=1))
                    .values(status="sent")
                )
                await connection.execute(
                    update(outbox)
                    .where(outbox.c.event_id == UUID(int=2))
                    .values(status="failed")
                )
            requests: list[bytes] = []
            client = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda request: (
                        requests.append(request.read()) or httpx.Response(200)
                    )
                )
            )
            sender = MeteringSender(engine, "http://metering", "secret", client=client)
            await sender.deliver_pending_once()
            assert requests == []
            await client.aclose()

    asyncio.run(run())


def test_sender_notifies_only_after_accepted_batch_is_committed() -> None:
    async def run() -> None:
        async with app.router.lifespan_context(app):
            engine = app.state.engine
            await seed_events(engine, 1)
            statuses: list[object] = []

            async def on_delivered() -> None:
                rows = await read_events(engine)
                statuses.append(rows[0]["status"])

            transport = httpx.MockTransport(lambda request: httpx.Response(200))
            async with httpx.AsyncClient(transport=transport) as client:
                sender = MeteringSender(
                    engine,
                    "http://metering",
                    "secret",
                    client=client,
                    on_delivered=on_delivered,
                )
                await sender.deliver_pending_once()

            assert statuses == ["sent"]

    asyncio.run(run())


def test_lifespan_allows_disabled_sender_and_rejects_partial_configuration(
    monkeypatch,
) -> None:
    async def run() -> None:
        monkeypatch.delenv("METERING_URL", raising=False)
        monkeypatch.delenv("METERING_TOKEN", raising=False)
        async with app.router.lifespan_context(app):
            assert not hasattr(app.state, "metering_sender")

        monkeypatch.setenv("METERING_URL", "http://metering")
        monkeypatch.delenv("METERING_TOKEN", raising=False)
        with pytest.raises(ValueError, match="must be configured together"):
            async with app.router.lifespan_context(app):
                pass

    asyncio.run(run())


def test_http_400_marks_whole_batch_failed_and_retains_rows(caplog) -> None:
    async def run() -> None:
        async with app.router.lifespan_context(app):
            engine = app.state.engine
            await seed_events(engine, 2)
            client = httpx.AsyncClient(
                transport=httpx.MockTransport(lambda request: httpx.Response(400))
            )
            sender = MeteringSender(engine, "http://metering", "secret", client=client)
            await sender.deliver_pending_once()
            rows = await read_events(engine)
            assert len(rows) == 2
            assert {row["status"] for row in rows} == {"failed"}
            assert {row["attempts"] for row in rows} == {1}
            assert "status=400 batch_size=2" in caplog.text
            assert "subject-pseudonym" not in caplog.text
            await client.aclose()

    asyncio.run(run())


def test_server_and_transport_failures_replay_identical_batch_after_retry_after() -> (
    None
):
    async def run() -> None:
        async with app.router.lifespan_context(app):
            engine = app.state.engine
            rows = await seed_events(engine, 2)
            seen: list[tuple[str, bytes]] = []
            delays: list[float] = []
            response_statuses = iter([503, None, 200])

            def handler(request: httpx.Request) -> httpx.Response:
                seen.append((request.headers["authorization"], request.read()))
                status = next(response_statuses)
                if status is None:
                    raise httpx.ConnectError("offline", request=request)
                return httpx.Response(status, headers={"Retry-After": "31"})

            async def sleep(delay: float) -> None:
                delays.append(delay)

            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            sender = MeteringSender(
                engine,
                "http://metering",
                "secret",
                client=client,
                sleep=sleep,
                jitter=lambda: 0.5,
            )
            await sender.deliver_batch(rows)
            assert len(seen) == 3
            assert all(auth == "Bearer secret" for auth, _ in seen)
            assert len({body for _, body in seen}) == 1
            assert delays == [31, 1]
            assert all(row["status"] == "sent" for row in await read_events(engine))
            await client.aclose()

    asyncio.run(run())


def test_malformed_retry_after_uses_bounded_jittered_backoff() -> None:
    async def run() -> None:
        async with app.router.lifespan_context(app):
            engine = app.state.engine
            rows = await seed_events(engine, 1)
            delays: list[float] = []
            statuses = iter([503, 200])
            client = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda request: httpx.Response(
                        next(statuses), headers={"Retry-After": "soon"}
                    )
                )
            )

            async def sleep(delay: float) -> None:
                delays.append(delay)

            sender = MeteringSender(
                engine,
                "http://metering",
                "secret",
                client=client,
                sleep=sleep,
                jitter=lambda: 0.5,
            )
            await sender.deliver_batch(rows)
            assert delays == [0.5]
            await client.aclose()

    asyncio.run(run())


@pytest.mark.parametrize("retry_after", ["0", "-5"])
def test_non_positive_retry_after_uses_bounded_jittered_backoff(
    retry_after: str,
) -> None:
    async def run() -> None:
        async with app.router.lifespan_context(app):
            engine = app.state.engine
            rows = await seed_events(engine, 1)
            delays: list[float] = []
            statuses = iter([503, 200])
            client = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda request: httpx.Response(
                        next(statuses), headers={"Retry-After": retry_after}
                    )
                )
            )

            async def sleep(delay: float) -> None:
                delays.append(delay)

            sender = MeteringSender(
                engine,
                "http://metering",
                "secret",
                client=client,
                sleep=sleep,
                jitter=lambda: 0.5,
            )
            await sender.deliver_batch(rows)
            assert delays == [0.5]
            await client.aclose()

    asyncio.run(run())


def test_lost_success_response_replays_same_ids_and_remote_deduplicates() -> None:
    async def run() -> None:
        async with app.router.lifespan_context(app):
            engine = app.state.engine
            rows = await seed_events(engine, 2)
            accepted_ids: set[str] = set()
            acceptance_count = 0
            received_ids: list[list[str]] = []
            requests = 0

            def handler(request: httpx.Request) -> httpx.Response:
                nonlocal acceptance_count, requests
                requests += 1
                payload = json.loads(request.read())
                assert isinstance(payload, dict)
                assert isinstance(payload["events"], list)
                event_ids = [event["event_id"] for event in payload["events"]]
                received_ids.append(event_ids)
                acceptance_count += sum(
                    event_id not in accepted_ids for event_id in event_ids
                )
                accepted_ids.update(event_ids)
                if requests == 1:
                    raise httpx.ConnectError("response lost", request=request)
                return httpx.Response(200)

            async def sleep(delay: float) -> None:
                assert delay >= 0

            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            sender = MeteringSender(
                engine,
                "http://metering",
                "secret",
                client=client,
                sleep=sleep,
                jitter=lambda: 0,
            )
            await sender.deliver_batch(rows)
            expected_ids = [str(row["event_id"]) for row in rows]
            assert received_ids == [expected_ids, expected_ids]
            assert accepted_ids == set(expected_ids)
            assert acceptance_count == 2
            assert all(row["status"] == "sent" for row in await read_events(engine))
            await client.aclose()

    asyncio.run(run())


@pytest.mark.parametrize("status", [401, 413, 415, 201, 429])
def test_unexpected_response_stops_without_marking_events_sent(status: int) -> None:
    async def run() -> None:
        async with app.router.lifespan_context(app):
            engine = app.state.engine
            await seed_events(engine, 1)
            client = httpx.AsyncClient(
                transport=httpx.MockTransport(lambda request: httpx.Response(status))
            )
            sender = MeteringSender(engine, "http://metering", "secret", client=client)
            with pytest.raises(RuntimeError, match="sender stopped"):
                await sender.deliver_pending_once()
            rows = await read_events(engine)
            assert rows[0]["status"] == "pending"
            assert rows[0]["attempts"] == 1
            await client.aclose()

    asyncio.run(run())
