"""Browser page and static asset tests."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx

from kotiki.main import CatColor, app


@asynccontextmanager
async def client_context() -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            yield client


def test_root_serves_playable_canvas_and_palette_from_cat_colors() -> None:
    async def request_page() -> httpx.Response:
        async with client_context() as client:
            return await client.get("/")

    response = asyncio.run(request_page())

    assert response.status_code == 200
    assert response.headers["content-security-policy"] == (
        "default-src 'self'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'"
    )
    assert response.headers["x-content-type-options"] == "nosniff"
    assert 'id="join-form"' in response.text
    assert 'pattern="[A-Za-z0-9_.:\\-]+"' in response.text
    assert 'id="field"' in response.text
    assert 'id="place-cat"' in response.text
    assert 'id="color"' in response.text
    assert 'src="/assets/app.js"' in response.text
    for color in CatColor:
        assert f'value="{color.value}"' in response.text


def test_root_static_assets_are_served() -> None:
    async def request_assets() -> tuple[httpx.Response, httpx.Response]:
        async with client_context() as client:
            return (
                await client.get("/assets/app.js"),
                await client.get("/assets/app.css"),
            )

    script, stylesheet = asyncio.run(request_assets())

    assert script.status_code == 200
    assert "setTimeout" in script.text
    assert "/api/field" in script.text
    assert stylesheet.status_code == 200
    assert "image-rendering: pixelated" in stylesheet.text


def test_web_page_openapi_documents_existing_game_apis() -> None:
    paths = app.openapi()["paths"]

    assert "/api/session" in paths
    assert "/api/cats" in paths
    assert "/api/field" in paths


def test_unauthorized_placement_requires_joining_again() -> None:
    script = (Path(__file__).parents[1] / "src/kotiki/web/app.js").read_text(
        encoding="utf-8"
    )
    placement_flow = script.split('const response = await fetch("/api/cats",', 1)[
        1
    ].split("} catch (error)", 1)[0]
    assert "if (response.status === 401)" in placement_flow
    unauthorized_branch = placement_flow.split("if (response.status === 401)", 1)[
        1
    ].split("if (response.status === 429)", 1)[0]

    assert "player = null" in unauthorized_branch
    assert "placeButton.disabled = true" in unauthorized_branch
    assert "Join again" in unauthorized_branch
    assert (
        "player = null"
        not in placement_flow.split("if (response.status === 429)", 1)[1]
    )


def test_conflicting_join_preserves_existing_player_session() -> None:
    script = (Path(__file__).parents[1] / "src/kotiki/web/app.js").read_text(
        encoding="utf-8"
    )
    join_flow = script.split('joinForm.addEventListener("submit"', 1)[1].split(
        'canvas.addEventListener("pointermove"', 1
    )[0]
    conflict_branch = join_flow.split("if (response.status === 409)", 1)[1].split(
        "if (!response.ok)", 1
    )[0]

    assert "player = null" not in conflict_branch
    assert "placeButton.disabled" not in conflict_branch
