"""Cat placement API and transactional cooldown tests."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

import httpx
import pytest
from sqlalchemy import func, select, text, update

from kotiki.main import app
from kotiki.models import cats, players


@asynccontextmanager
async def client_context() -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            yield client


async def join(client: httpx.AsyncClient, name: str, team: str) -> None:
    response = await client.post("/api/session", json={"name": name, "team": team})
    assert response.status_code == 201


def test_player_can_place_cat_and_receives_server_team_and_uuid7_event() -> None:
    async def place_and_read() -> tuple[httpx.Response, dict[str, object]]:
        async with client_context() as client:
            await join(client, "Mochi", "red")
            response = await client.post(
                "/api/cats", json={"x": 12, "y": 23, "color": "#ff595e"}
            )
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
            return response, dict(cat)

    response, cat = asyncio.run(place_and_read())

    assert response.status_code == 200
    assert response.json() == {"x": 12, "y": 23, "color": "#ff595e", "team": "red"}
    assert "player_id" not in response.json()
    assert cat["team"] == "red"
    assert cat["color"] == "#ff595e"
    assert cat["event_id"].version == 7
    assert cat["placed_at"] is not None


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
            return await client.post("/api/cats", json=payload)

    response = asyncio.run(request())

    assert response.status_code == 422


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
        httpx.Response, httpx.Response, httpx.Response, dict[str, object]
    ]:
        async with client_context() as first_client:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as second_client:
                await join(first_client, "Mochi", "red")
                await join(second_client, "Pocky", "blue")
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
                return first, replacement, limited, dict(cat)

    first, replacement, limited, cat = asyncio.run(run_placements())

    assert first.status_code == 200
    assert replacement.status_code == 200
    assert replacement.json()["team"] == "blue"
    assert cat["team"] == "blue"
    assert cat["color"] == "#1982c4"
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "1"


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
