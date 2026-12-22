"""Cat placement API and transactional cooldown tests."""

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime
from hashlib import sha256
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError

from kotiki.main import app
from kotiki.models import cats, outbox, players


@asynccontextmanager
async def client_context() -> AsyncGenerator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            yield client


async def join(client: httpx.AsyncClient, name: str, team: str) -> None:
    response = await client.post("/api/session", json={"name": name, "team": team})
    assert response.status_code == 201


def test_metrics_are_disabled_without_observability(monkeypatch) -> None:
    async def run() -> None:
        monkeypatch.delenv("KOTIKI_METRICS_ENABLED", raising=False)
        async with client_context() as client:
            assert (await client.get("/metrics")).status_code == 404

    asyncio.run(run())


def test_metrics_track_committed_placements_and_pending_metering(monkeypatch) -> None:
    async def scrape(client: httpx.AsyncClient) -> dict[str, float]:
        response = await client.get("/metrics")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/plain")
        return {
            sample: float(value)
            for sample, value in (
                line.split()
                for line in response.text.splitlines()
                if line and not line.startswith("#")
            )
        }

    async def run() -> None:
        monkeypatch.setenv("KOTIKI_METRICS_ENABLED", "1")
        async with client_context() as client:
            before = await scrape(client)
            await join(client, "Mochi", "red")
            placement = {"x": 17, "y": 28, "color": "#ff595e"}
            assert (await client.post("/api/cats", json=placement)).status_code == 200
            assert (await client.post("/api/cats", json=placement)).status_code == 429

            async with app.state.engine.begin() as connection:
                event_id = await connection.scalar(
                    select(cats.c.event_id).where(cats.c.x == 17, cats.c.y == 28)
                )
                await connection.execute(
                    update(outbox)
                    .where(outbox.c.event_id == event_id)
                    .values(
                        occurred_at=text("clock_timestamp() - interval '30 seconds'")
                    )
                )

            after = await scrape(client)
            assert after['kotiki_cat_placements_total{team="red"}'] == 1
            assert after['kotiki_cat_placements_total{team="blue"}'] == 0
            pending = "kotiki_outbox_pending_events"
            assert after[pending] == before[pending] + 1
            assert after["kotiki_outbox_oldest_pending_age_seconds"] >= 30
            cpu_time = "process_cpu_seconds_total"
            assert after[cpu_time] >= before[cpu_time]

            async with app.state.engine.begin() as connection:
                await connection.execute(
                    update(outbox)
                    .where(outbox.c.event_id == event_id)
                    .values(status="sent")
                )
            assert (await scrape(client))[pending] == before[pending]

    asyncio.run(run())


def test_placement_publishes_field_update_after_commit() -> None:
    async def run() -> None:
        async with client_context() as client:
            await join(client, "Mochi", "red")
            notifications: list[tuple[str, dict[str, int | str]]] = []

            async def publish(topic: str, data: dict[str, int | str]) -> bool:
                async with app.state.engine.connect() as connection:
                    row = (
                        await connection.execute(
                            select(cats.c.color, cats.c.team).where(
                                cats.c.x == data["x"], cats.c.y == data["y"]
                            )
                        )
                    ).one()
                    assert tuple(row) == (data["color"], data["team"])
                notifications.append((topic, data))
                return True

            app.state.broadcast = SimpleNamespace(publish=publish)
            response = await client.post(
                "/api/cats", json={"x": 16, "y": 27, "color": "#ff595e"}
            )
            assert response.status_code == 200
            assert notifications == [("field", response.json())]
            assert response.headers["X-Field-Update-Published"] == "true"

    asyncio.run(run())


def test_kafka_mode_queues_one_cat_placed_event_for_a_committed_move(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def run() -> None:
        async def idle() -> None:
            pass

        async def wait_for_ack(topic: str, value: bytes, *, key: bytes) -> None:
            await asyncio.Event().wait()

        monkeypatch.setenv("KOTIKI_EVENT_TRANSPORT", "kafka")
        monkeypatch.setenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
        producer = SimpleNamespace(start=idle, stop=idle, send_and_wait=wait_for_ack)
        monkeypatch.setattr("kotiki.main.create_kafka_producer", lambda _: producer)
        async with client_context() as client:
            await join(client, "Mochi", "red")
            player_id = UUID(client.cookies["kotiki_session"])
            subject_id = sha256(
                b"kotiki:metering:subject:v1:" + player_id.bytes
            ).hexdigest()
            placement = {"x": 16, "y": 27, "color": "#ff595e"}

            response = await client.post("/api/cats", json=placement)
            assert response.status_code == 200
            assert (await client.post("/api/cats", json=placement)).status_code == 429

            async with app.state.engine.connect() as connection:
                event_id, placed_at = (
                    await connection.execute(
                        select(cats.c.event_id, cats.c.placed_at).where(
                            cats.c.x == placement["x"], cats.c.y == placement["y"]
                        )
                    )
                ).one()
                queued = (
                    await connection.execute(
                        text(
                            "SELECT event_id, topic, partition_key, payload "
                            "FROM kafka_outbox "
                            "WHERE payload ->> 'subject_id' = :subject_id"
                        ),
                        {"subject_id": subject_id},
                    )
                ).one()
                direct_event_count = await connection.scalar(
                    select(func.count())
                    .select_from(outbox)
                    .where(outbox.c.subject_id == subject_id)
                )

            assert direct_event_count == 0
            assert (queued.event_id, queued.topic, queued.partition_key) == (
                event_id,
                "cat.placed",
                "red",
            )
            assert queued.payload == {
                **response.json(),
                "event_id": str(event_id),
                "tenant_id": "red",
                "subject_id": subject_id,
                "meter": "cats_placed",
                "quantity": 1,
                "occurred_at": placed_at.isoformat().replace("+00:00", "Z"),
            }

    asyncio.run(run())


def test_kafka_mode_starts_and_stops_the_producer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def run() -> None:
        delivered = asyncio.Event()
        lifecycle: list[str] = []
        received: list[tuple[str, bytes, dict[str, object]]] = []
        subject_id = ""

        class Producer:
            def __init__(self, bootstrap_servers: str) -> None:
                assert bootstrap_servers == "kafka:9092"

            async def start(self) -> None:
                lifecycle.append("start")

            async def stop(self) -> None:
                lifecycle.append("stop")

            async def send_and_wait(
                self, topic: str, value: bytes, *, key: bytes
            ) -> None:
                payload = json.loads(value)
                if payload["subject_id"] == subject_id:
                    received.append((topic, key, payload))
                    delivered.set()

        monkeypatch.setenv("KOTIKI_EVENT_TRANSPORT", "kafka")
        monkeypatch.setenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
        monkeypatch.setattr(
            "kotiki.main.create_kafka_producer", Producer, raising=False
        )
        async with client_context() as client:
            await join(client, "Mochi", "blue")
            player_id = UUID(client.cookies["kotiki_session"])
            subject_id = sha256(
                b"kotiki:metering:subject:v1:" + player_id.bytes
            ).hexdigest()
            response = await client.post(
                "/api/cats", json={"x": 18, "y": 29, "color": "#ff595e"}
            )
            assert response.status_code == 200
            assert lifecycle == ["start"]
            await asyncio.wait_for(delivered.wait(), timeout=5)

        assert lifecycle == ["start", "stop"]
        [(topic, key, payload)] = received
        assert (topic, key) == ("cat.placed", b"blue")
        assert response.json().items() <= payload.items()

    asyncio.run(run())


def test_player_can_place_cat_and_receives_server_team_and_uuid7_event() -> None:
    async def place_and_read() -> tuple[httpx.Response, dict[str, object]]:
        async with client_context() as client:
            await join(client, "Mochi", "red")
            response = await client.post(
                "/api/cats", json={"x": 12, "y": 23, "color": "#ff595e"}
            )
            player_id = UUID(client.cookies["kotiki_session"])
            async with app.state.engine.connect() as connection:
                cat = (
                    (
                        await connection.execute(
                            select(cats).where(cats.c.x == 12, cats.c.y == 23)
                        )
                    )
                    .mappings()
                    .one()
                )
                event = (
                    (
                        await connection.execute(
                            text("SELECT * FROM outbox WHERE event_id = :event_id"),
                            {"event_id": cat["event_id"]},
                        )
                    )
                    .mappings()
                    .one()
                )
            return response, dict(cat), dict(event), player_id

    response, cat, event, player_id = asyncio.run(place_and_read())

    assert response.status_code == 200
    assert response.json() == {"x": 12, "y": 23, "color": "#ff595e", "team": "red"}
    assert "player_id" not in response.json()
    assert cat["team"] == "red"
    assert cat["color"] == "#ff595e"
    assert cat["event_id"].version == 7
    assert cat["placed_at"] is not None
    assert event["event_id"] == cat["event_id"]
    assert event["tenant_id"] == "red"
    assert (
        event["subject_id"]
        == sha256(b"kotiki:metering:subject:v1:" + player_id.bytes).hexdigest()
    )
    assert event["subject_id"] != str(player_id)
    assert event["meter"] == "cats_placed"
    assert event["quantity"] == 1
    assert event["occurred_at"] == cat["placed_at"]
    assert event["status"] == "pending"
    assert event["attempts"] == 0


@pytest.mark.parametrize(
    "payload",
    [
        {"x": -1, "y": 0, "color": "#ff595e"},
        {"x": 64, "y": 0, "color": "#ff595e"},
        {"x": 0, "y": 64, "color": "#ff595e"},
        {"x": True, "y": 0, "color": "#ff595e"},
        {"x": 0.5, "y": 0, "color": "#ff595e"},
        {"x": "1", "y": 0, "color": "#ff595e"},
        {"x": 0, "y": 0, "color": "red"},
        {"x": 0, "y": 0, "color": "#ff595E"},
        {"x": 0, "y": 0, "color": "#ff595e", "team": "blue"},
    ],
)
def test_invalid_placement_payload_is_rejected(payload: dict[str, object]) -> None:
    async def request() -> httpx.Response:
        async with client_context() as client:
            await join(client, "Mochi", "red")
            player_id = UUID(client.cookies["kotiki_session"])
            response = await client.post("/api/cats", json=payload)
            async with app.state.engine.connect() as connection:
                event_count = await connection.scalar(
                    text("SELECT count(*) FROM outbox WHERE subject_id = :subject_id"),
                    {
                        "subject_id": sha256(
                            b"kotiki:metering:subject:v1:" + player_id.bytes
                        ).hexdigest()
                    },
                )
            return response, event_count

    response, event_count = asyncio.run(request())

    assert response.status_code == 422
    assert event_count == 0


@pytest.mark.parametrize(
    "cookie", [None, "not-a-uuid", "00000000-0000-0000-0000-000000000001"]
)
def test_placement_requires_a_valid_session(cookie: str | None) -> None:
    async def request() -> httpx.Response:
        async with client_context() as client:
            if cookie is not None:
                client.cookies.set("kotiki_session", cookie)
            return await client.post(
                "/api/cats", json={"x": 0, "y": 0, "color": "#ff595e"}
            )

    response = asyncio.run(request())

    assert response.status_code == 401


def test_expired_session_cannot_place_cat() -> None:
    async def create_and_expire() -> httpx.Response:
        async with client_context() as client:
            await join(client, "Mochi", "red")
            player_id = UUID(client.cookies["kotiki_session"])
            async with app.state.engine.begin() as connection:
                await connection.execute(
                    update(players)
                    .where(players.c.id == player_id)
                    .values(
                        session_expires_at=text(
                            "CURRENT_TIMESTAMP - INTERVAL '1 second'"
                        )
                    )
                )
            return await client.post(
                "/api/cats", json={"x": 0, "y": 0, "color": "#ff595e"}
            )

    response = asyncio.run(create_and_expire())

    assert response.status_code == 401
    assert "kotiki_session" not in response.text


def test_other_player_can_replace_cat_but_previous_player_remains_limited() -> None:
    async def run_placements() -> tuple[
        httpx.Response,
        httpx.Response,
        httpx.Response,
        dict[str, object],
        list[dict[str, object]],
    ]:
        async with client_context() as first_client:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as second_client:
                await join(first_client, "Mochi", "red")
                await join(second_client, "Pocky", "blue")
                first_player_id = UUID(first_client.cookies["kotiki_session"])
                second_player_id = UUID(second_client.cookies["kotiki_session"])
                first = await first_client.post(
                    "/api/cats", json={"x": 1, "y": 1, "color": "#ff595e"}
                )
                replacement = await second_client.post(
                    "/api/cats", json={"x": 1, "y": 1, "color": "#1982c4"}
                )
                limited = await first_client.post(
                    "/api/cats", json={"x": 2, "y": 2, "color": "#ff595e"}
                )
                async with app.state.engine.connect() as connection:
                    cat = (
                        (
                            await connection.execute(
                                select(cats).where(cats.c.x == 1, cats.c.y == 1)
                            )
                        )
                        .mappings()
                        .one()
                    )
                    events = (
                        (
                            await connection.execute(
                                text(
                                    "SELECT * FROM outbox "
                                    "WHERE subject_id IN "
                                    "(:first_subject, :second_subject) "
                                    "ORDER BY tenant_id"
                                ),
                                {
                                    "first_subject": sha256(
                                        b"kotiki:metering:subject:v1:"
                                        + first_player_id.bytes
                                    ).hexdigest(),
                                    "second_subject": sha256(
                                        b"kotiki:metering:subject:v1:"
                                        + second_player_id.bytes
                                    ).hexdigest(),
                                },
                            )
                        )
                        .mappings()
                        .all()
                    )
                return (
                    first,
                    replacement,
                    limited,
                    dict(cat),
                    [dict(row) for row in events],
                )

    first, replacement, limited, cat, events = asyncio.run(run_placements())

    assert first.status_code == 200
    assert replacement.status_code == 200
    assert replacement.json()["team"] == "blue"
    assert cat["team"] == "blue"
    assert cat["color"] == "#1982c4"
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "1"
    assert len(events) == 2
    assert events[0]["event_id"] != events[1]["event_id"]
    assert {event["tenant_id"] for event in events} == {"red", "blue"}


def test_outbox_insert_failure_rolls_back_cell_replacement_and_cooldown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail_duplicate_event_insert() -> tuple[
        dict[str, object], datetime, UUID, datetime
    ]:
        async with client_context() as client:
            await join(client, "Mochi", "red")
            player_id = UUID(client.cookies["kotiki_session"])
            first = await client.post(
                "/api/cats", json={"x": 20, "y": 20, "color": "#ff595e"}
            )
            assert first.status_code == 200
            async with app.state.engine.connect() as connection:
                previous_cat = (
                    (
                        await connection.execute(
                            select(cats).where(cats.c.x == 20, cats.c.y == 20)
                        )
                    )
                    .mappings()
                    .one()
                )
            fixed_event_id = uuid4()
            async with app.state.engine.begin() as connection:
                await connection.execute(
                    text(
                        "INSERT INTO outbox "
                        "(event_id, tenant_id, subject_id, meter, quantity, "
                        "occurred_at) VALUES "
                        "(:event_id, 'red', :subject_id, 'cats_placed', 1, now())"
                    ),
                    {
                        "event_id": fixed_event_id,
                        "subject_id": sha256(
                            b"kotiki:metering:subject:v1:" + player_id.bytes
                        ).hexdigest(),
                    },
                )
                await connection.execute(
                    update(players)
                    .where(players.c.id == player_id)
                    .values(
                        last_placed_at=text("clock_timestamp() - interval '2 seconds'")
                    )
                )
                cooldown_before = await connection.scalar(
                    select(players.c.last_placed_at).where(players.c.id == player_id)
                )

            monkeypatch.setattr("kotiki.main.uuid7", lambda: fixed_event_id)
            with pytest.raises(IntegrityError):
                await client.post(
                    "/api/cats", json={"x": 20, "y": 20, "color": "#1982c4"}
                )

            async with app.state.engine.connect() as connection:
                current_cat = (
                    (
                        await connection.execute(
                            select(cats).where(cats.c.x == 20, cats.c.y == 20)
                        )
                    )
                    .mappings()
                    .one()
                )
                cooldown_after = await connection.scalar(
                    select(players.c.last_placed_at).where(players.c.id == player_id)
                )
            return (
                dict(current_cat),
                cooldown_after,
                previous_cat["event_id"],
                cooldown_before,
            )

    async def run_test() -> tuple[dict[str, object], datetime, UUID, datetime]:
        return await fail_duplicate_event_insert()

    current_cat, cooldown_after, original_event_id, cooldown_before = asyncio.run(
        run_test()
    )

    assert current_cat["event_id"] == original_event_id
    assert current_cat["color"] == "#ff595e"
    assert cooldown_after == cooldown_before


def test_backdated_cooldown_allows_another_placement() -> None:
    async def place_after_cooldown() -> httpx.Response:
        async with client_context() as client:
            await join(client, "Mochi", "red")
            player_id = UUID(client.cookies["kotiki_session"])
            first = await client.post(
                "/api/cats", json={"x": 3, "y": 3, "color": "#ff595e"}
            )
            assert first.status_code == 200
            async with app.state.engine.begin() as connection:
                await connection.execute(
                    update(players)
                    .where(players.c.id == player_id)
                    .values(
                        last_placed_at=text("CURRENT_TIMESTAMP - INTERVAL '2 seconds'")
                    )
                )
            return await client.post(
                "/api/cats", json={"x": 4, "y": 4, "color": "#ff595e"}
            )

    response = asyncio.run(place_after_cooldown())

    assert response.status_code == 200


def test_request_waiting_for_player_lock_checks_cooldown_after_lock() -> None:
    async def run_locked_request() -> tuple[httpx.Response, bool]:
        async with client_context() as client:
            await join(client, "Mochi", "red")
            player_id = UUID(client.cookies["kotiki_session"])
            engine = app.state.engine
            async with engine.connect() as lock_connection:
                transaction = await lock_connection.begin()
                await lock_connection.execute(
                    select(players.c.id)
                    .where(players.c.id == player_id)
                    .with_for_update()
                )
                placement_task = asyncio.create_task(
                    client.post(
                        "/api/cats",
                        json={"x": 5, "y": 5, "color": "#ff595e"},
                    )
                )

                async def wait_until_blocked() -> None:
                    while True:
                        async with engine.connect() as observer:
                            blocked = await observer.scalar(
                                text(
                                    """
                                    SELECT count(*) > 0
                                    FROM pg_stat_activity
                                    WHERE wait_event_type = 'Lock'
                                      AND query ILIKE '%FOR UPDATE%'
                                      AND pid <> pg_backend_pid()
                                    """
                                )
                            )
                        if blocked:
                            return
                        await asyncio.sleep(0.01)

                try:
                    await asyncio.wait_for(wait_until_blocked(), timeout=5)
                    await lock_connection.execute(
                        update(players)
                        .where(players.c.id == player_id)
                        .values(last_placed_at=func.clock_timestamp())
                    )
                finally:
                    await transaction.commit()

                response = await placement_task
                async with engine.connect() as reader:
                    created = await reader.scalar(
                        select(func.count())
                        .select_from(cats)
                        .where(cats.c.x == 5, cats.c.y == 5)
                    )
                return response, bool(created)

    response, cell_created = asyncio.run(run_locked_request())

    assert response.status_code == 429
    assert response.headers["retry-after"] == "1"
    assert cell_created is False


def test_concurrent_placements_allow_only_one_per_player() -> None:
    async def run_requests() -> tuple[list[int], int]:
        async with client_context() as first_client:
            await join(first_client, "Mochi", "red")
            cookie = first_client.cookies["kotiki_session"]
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                cookies={"kotiki_session": cookie},
            ) as second_client:
                responses = await asyncio.gather(
                    first_client.post(
                        "/api/cats",
                        json={"x": 6, "y": 6, "color": "#ff595e"},
                    ),
                    second_client.post(
                        "/api/cats",
                        json={"x": 7, "y": 7, "color": "#1982c4"},
                    ),
                )

            async with app.state.engine.connect() as connection:
                placed = await connection.scalar(
                    select(func.count()).select_from(cats).where(cats.c.x.in_({6, 7}))
                )
            return sorted(response.status_code for response in responses), placed

    statuses, placed = asyncio.run(run_requests())

    assert statuses == [200, 429]
    assert placed == 1
