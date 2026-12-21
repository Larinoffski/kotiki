"""Public board snapshot API tests."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import delete, select

from kotiki.main import app
from kotiki.models import cats, outbox
from load import reset_field


@asynccontextmanager
async def client_context() -> AsyncGenerator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            async with app.state.engine.begin() as connection:
                await connection.execute(delete(cats))
            try:
                yield client
            finally:
                async with app.state.engine.begin() as connection:
                    await connection.execute(delete(cats))


def test_empty_snapshot_is_public_and_uses_startup_dimensions(monkeypatch) -> None:
    monkeypatch.setenv("BOARD_SIZE", "17")
    monkeypatch.setenv("CELL_PIXELS", "4")

    async def request() -> httpx.Response:
        async with client_context() as client:
            return await client.get("/api/field")

    response = asyncio.run(request())

    assert response.status_code == 200
    assert response.json() == {"N": 17, "k": 4, "cats": []}
    assert response.headers["cache-control"] == "no-store"


def test_field_openapi_documents_snapshot_response() -> None:
    openapi = app.openapi()
    operation = openapi["paths"]["/api/field"]["get"]

    response_schema = operation["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    assert response_schema["$ref"].endswith("/FieldSnapshot")
    properties = openapi["components"]["schemas"]["FieldSnapshot"]["properties"]
    assert set(properties) == {"N", "k", "cats"}


def test_snapshot_is_sorted_sparse_and_exposes_only_public_cat_fields() -> None:
    async def place_and_fetch() -> httpx.Response:
        async with client_context() as client:
            for name, team, x, y, color in [
                ("Mochi", "red", 5, 3, "#ff595e"),
                ("Pocky", "blue", 1, 1, "#1982c4"),
                ("Nori", "red", 2, 3, "#8ac926"),
            ]:
                client.cookies.clear()
                session = await client.post(
                    "/api/session", json={"name": name, "team": team}
                )
                assert session.status_code == 201
                placement = await client.post(
                    "/api/cats", json={"x": x, "y": y, "color": color}
                )
                assert placement.status_code == 200

            client.cookies.clear()
            return await client.get("/api/field")

    response = asyncio.run(place_and_fetch())

    assert response.status_code == 200
    assert response.json() == {
        "N": 64,
        "k": 1,
        "cats": [
            {"x": 1, "y": 1, "color": "#1982c4", "team": "blue"},
            {"x": 2, "y": 3, "color": "#8ac926", "team": "red"},
            {"x": 5, "y": 3, "color": "#ff595e", "team": "red"},
        ],
    }
    assert all(
        set(cat) == {"x", "y", "color", "team"} for cat in response.json()["cats"]
    )


def test_snapshot_contains_only_the_latest_occupant_after_replacement() -> None:
    async def replace_and_fetch() -> httpx.Response:
        async with client_context() as client:
            client.cookies.clear()
            first_session = await client.post(
                "/api/session", json={"name": "Mochi", "team": "red"}
            )
            assert first_session.status_code == 201
            first_placement = await client.post(
                "/api/cats", json={"x": 7, "y": 9, "color": "#ff595e"}
            )
            assert first_placement.status_code == 200

            client.cookies.clear()
            second_session = await client.post(
                "/api/session", json={"name": "Pocky", "team": "blue"}
            )
            assert second_session.status_code == 201
            replacement = await client.post(
                "/api/cats", json={"x": 7, "y": 9, "color": "#1982c4"}
            )
            assert replacement.status_code == 200

            client.cookies.clear()
            return await client.get("/api/field")

    response = asyncio.run(replace_and_fetch())

    assert response.status_code == 200
    assert response.json()["cats"] == [
        {"x": 7, "y": 9, "color": "#1982c4", "team": "blue"}
    ]


def test_reset_field_preserves_session_and_metering_and_notifies_after_commit() -> None:
    async def run() -> None:
        async with client_context() as client:
            session = await client.post(
                "/api/session", json={"name": "Mochi", "team": "red"}
            )
            assert session.status_code == 201
            placement = await client.post(
                "/api/cats", json={"x": 2, "y": 3, "color": "#ff595e"}
            )
            assert placement.status_code == 200
            async with app.state.engine.connect() as connection:
                event_id = await connection.scalar(select(cats.c.event_id))
                assert event_id is not None

            notifications = []

            async def publish(topic: str, data: dict[str, int | str]) -> bool:
                assert (await client.get("/api/field")).json()["cats"] == []
                notifications.append((topic, data))
                return True

            broadcast = SimpleNamespace(publish=publish)
            assert await reset_field.clear_and_notify(app.state.engine, broadcast) == 1

            assert notifications == [("field", {})]
            assert (await client.get("/api/session")).status_code == 200
            async with app.state.engine.connect() as connection:
                queued_event_id = await connection.scalar(
                    select(outbox.c.event_id).where(outbox.c.event_id == event_id)
                )
                assert queued_event_id == event_id

    asyncio.run(run())


@pytest.mark.parametrize(
    ("environment", "database_host"),
    [
        ("", "db"),
        ("test", "db"),
        ("staging", "db"),
        ("production", "db"),
        ("dev", "remote"),
    ],
)
def test_reset_field_rejects_nonlocal_development(
    monkeypatch: pytest.MonkeyPatch, environment: str, database_host: str
) -> None:
    monkeypatch.setenv("APP_ENV", environment)
    monkeypatch.setenv("DB_HOST", database_host)

    with pytest.raises(SystemExit, match="requires the local development stack"):
        asyncio.run(reset_field.main())
