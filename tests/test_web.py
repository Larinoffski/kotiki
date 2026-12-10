"""Browser page and static asset tests."""

import asyncio
import hashlib
import re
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
    assert 'id="place-cat"' not in response.text
    assert 'id="color"' in response.text
    for color in CatColor:
        assert f'value="{color.value}"' in response.text


def test_page_loads_the_current_script_instead_of_a_cached_release() -> None:
    async def check_script_url() -> None:
        async with client_context() as client:
            page = await client.get("/")
            pattern = r'<script src="(/assets/app\.js\?v=[a-f0-9]+)"'
            match = re.search(pattern, page.text)
            assert match is not None
            script = await client.get(match[1])

        assert page.headers["cache-control"] == "no-cache"
        assert script.status_code == 200
        version = hashlib.sha256(script.content).hexdigest()[:16]
        assert match[1] == f"/assets/app.js?v={version}"
        assert "/api/session" in script.text

    asyncio.run(check_script_url())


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


def test_root_serves_a_live_leaderboard_for_both_teams_and_all_periods() -> None:
    async def request_page_and_script() -> tuple[httpx.Response, httpx.Response]:
        async with client_context() as client:
            return await client.get("/"), await client.get("/assets/app.js")

    page, script = asyncio.run(request_page_and_script())

    assert page.status_code == 200
    assert '<table aria-labelledby="leaderboard-title">' in page.text
    assert 'id="cats-per-second"' in page.text
    for period in ("hour", "day", "week"):
        for team in ("red", "blue"):
            assert f'id="leaderboard-{team}-{period}"' in page.text
    assert script.status_code == 200
    assert "/api/leaderboard?period=" in script.text
    assert "void readLeaderboard();" in script.text


def test_web_page_openapi_documents_existing_game_apis() -> None:
    paths = app.openapi()["paths"]

    assert "/api/session" in paths
    assert "get" in paths["/api/session"]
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


def test_click_and_enter_place_the_selected_cat() -> None:
    script = (Path(__file__).parents[1] / "src/kotiki/web/app.js").read_text()
    click = script.split('canvas.addEventListener("click"', 1)[1].split("});", 1)[0]
    assert "showCell(cell);" in click
    assert "placeCat(cell)" in click
    keyboard = script.split('canvas.addEventListener("keydown"', 1)[1]
    enter = keyboard.split('event.key === "Enter"', 1)[1].split("return;", 1)[0]
    assert "placeCat(selectedCell)" in enter
    arrows = keyboard.split("const delta =", 1)[1].split("\n});", 1)[0]
    assert "showCell(" in arrows
    assert "placeCat(" not in arrows
