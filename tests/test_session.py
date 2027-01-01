"""Session creation, persistence, and cookie security tests."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select, text

from kotiki.main import app
from kotiki.models import players


def test_session_openapi_documents_json_request_body() -> None:
    operation = app.openapi()["paths"]["/api/session"]["post"]

    request_body = operation["requestBody"]
    assert request_body["required"] is True
    assert request_body["content"]["application/json"]["schema"]["$ref"].endswith(
        "/SessionInput"
    )


@asynccontextmanager
async def client_context() -> AsyncGenerator[httpx.AsyncClient]:
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        yield client


def test_new_session_persists_player_and_returns_secure_cookie(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")

    async def create_session() -> tuple[httpx.Response, dict[str, object]]:
        async with client_context() as client:
            response = await client.post(
                "/api/session", json={"name": "Luna-1", "team": "red"}
            )
            token = UUID(client.cookies["kotiki_session"])
            async with app.state.engine.connect() as connection:
                player = (
                    (
                        await connection.execute(
                            select(players).where(players.c.id == token)
                        )
                    )
                    .mappings()
                    .one()
                )
            return response, dict(player)

    response, player = asyncio.run(create_session())

    assert response.status_code == 201
    assert response.json() == {"name": "Luna-1", "team": "red"}
    assert "id" not in response.json()
    assert player["name"] == "Luna-1"
    assert player["team"] == "red"
    assert player["session_expires_at"] is not None
    assert response.headers["cache-control"] == "no-store"
    cookie = response.headers["set-cookie"]
    assert "kotiki_session=" in cookie
    assert "httponly" in cookie.lower()
    assert "samesite=lax" in cookie.lower()
    assert "path=/api" in cookie.lower()
    assert "max-age=86400" in cookie.lower()
    assert "secure" in cookie.lower()


def test_existing_session_is_idempotent_and_rejects_identity_changes() -> None:
    async def run_requests() -> tuple[httpx.Response, httpx.Response, httpx.Response]:
        async with client_context() as client:
            first = await client.post(
                "/api/session", json={"name": "Mochi", "team": "blue"}
            )
            repeated = await client.post(
                "/api/session", json={"name": "Mochi", "team": "blue"}
            )
            changed = await client.post(
                "/api/session", json={"name": "Mochi", "team": "red"}
            )
            return first, repeated, changed

    first, repeated, changed = asyncio.run(run_requests())

    assert first.status_code == 201
    assert repeated.status_code == 200
    assert repeated.json() == first.json()
    assert changed.status_code == 409


def test_current_session_restores_each_browser_identity() -> None:
    async def read_sessions() -> None:
        async with (
            client_context() as first,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as second,
        ):
            browsers = (
                (first, {"name": "Mochi", "team": "red"}),
                (second, {"name": "Luna", "team": "blue"}),
            )
            for client, identity in browsers:
                joined = await client.post("/api/session", json=identity)
                assert joined.status_code == 201

            for client, identity in browsers:
                current = await client.get("/api/session")
                assert current.status_code == 200
                assert current.json() == identity
                assert current.headers["cache-control"] == "no-store"
                assert "set-cookie" not in current.headers

    asyncio.run(read_sessions())


@pytest.mark.parametrize(
    "cookie", [None, "not-a-uuid", "00000000-0000-0000-0000-000000000001"]
)
def test_current_session_rejects_missing_or_invalid_cookie(cookie: str | None) -> None:
    async def request() -> httpx.Response:
        async with client_context() as client:
            if cookie is not None:
                client.cookies.set("kotiki_session", cookie)
            return await client.get("/api/session")

    response = asyncio.run(request())

    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers


def test_expired_cookie_starts_a_new_session() -> None:
    async def create_and_expire() -> tuple[
        httpx.Response, httpx.Response, httpx.Response
    ]:
        async with client_context() as client:
            created = await client.post(
                "/api/session", json={"name": "Mochi", "team": "red"}
            )
            token = client.cookies["kotiki_session"]
            async with app.state.engine.begin() as connection:
                await connection.execute(
                    players.update()
                    .where(players.c.id == UUID(token))
                    .values(
                        session_expires_at=text(
                            "CURRENT_TIMESTAMP - INTERVAL '1 second'"
                        )
                    )
                )
            expired = await client.get("/api/session")
            rejoined = await client.post(
                "/api/session", json={"name": "Mochi", "team": "red"}
            )
            return created, expired, rejoined

    created, expired, rejoined = asyncio.run(create_and_expire())

    assert created.status_code == 201
    assert expired.status_code == 401
    assert rejoined.status_code == 201
    assert rejoined.headers["set-cookie"] != created.headers["set-cookie"]


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "", "team": "red"},
        {"name": "name with spaces", "team": "red"},
        {"name": "x" * 33, "team": "red"},
        {"name": "Mochi", "team": "green"},
        {"name": "Mochi", "team": "red", "extra": True},
    ],
)
def test_invalid_session_input_is_rejected(payload: dict[str, object]) -> None:
    async def request() -> httpx.Response:
        async with client_context() as client:
            return await client.post("/api/session", json=payload)

    response = asyncio.run(request())

    assert response.status_code == 422


def test_session_rejects_non_json_content_type() -> None:
    async def request() -> httpx.Response:
        async with client_context() as client:
            return await client.post(
                "/api/session",
                content='{"name":"Mochi","team":"red"}',
                headers={"content-type": "text/plain"},
            )

    response = asyncio.run(request())

    assert response.status_code == 415


@pytest.mark.parametrize(
    "cookie", ["not-a-uuid", "00000000-0000-0000-0000-000000000001"]
)
def test_malformed_or_unknown_cookie_starts_a_new_session(cookie: str) -> None:
    async def request() -> httpx.Response:
        async with client_context() as client:
            client.cookies.set("kotiki_session", cookie)
            return await client.post(
                "/api/session",
                json={"name": "Mochi", "team": "red"},
            )

    response = asyncio.run(request())

    assert response.status_code == 201
    assert "kotiki_session=" in response.headers["set-cookie"]
    assert "secure" not in response.headers["set-cookie"].lower()
