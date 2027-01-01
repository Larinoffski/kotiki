"""Browser page and static asset tests."""

import asyncio
import hashlib
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from kotiki.main import CatColor, app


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


def test_browser_relays_field_events_and_preserves_resume_cursor() -> None:
    frame = b"id: field-generation:4\nevent: snapshot-required\ndata: {}\n\n"

    async def run() -> None:
        async with client_context() as client:

            async def open_stream(topic: str, last_event_id: str) -> httpx.Response:
                assert topic == "field"
                assert last_event_id == "field-generation:3"
                return httpx.Response(
                    200,
                    headers={"Content-Type": "text/event-stream"},
                    stream=httpx.ByteStream(frame),
                )

            app.state.broadcast = SimpleNamespace(open_stream=open_stream)
            page = await client.get("/")
            assert 'data-broadcast="enabled"' in page.text

            response = await client.get(
                "/api/events/field",
                headers={"Last-Event-ID": "field-generation:3"},
            )
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            assert response.headers["x-accel-buffering"] == "no"
            assert response.content == frame

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["disabled", "limited", "unreachable"])
def test_event_relay_returns_retryable_status_when_unavailable(mode: str) -> None:
    async def run() -> None:
        async with client_context() as client:

            async def open_stream(_topic: str, _last_event_id: str) -> httpx.Response:
                if mode == "unreachable":
                    raise httpx.ConnectError("upstream unavailable")
                return httpx.Response(503, headers={"Retry-After": "2"})

            app.state.broadcast = (
                None if mode == "disabled" else SimpleNamespace(open_stream=open_stream)
            )
            response = await client.get("/api/events/leaderboard")
            assert response.status_code == 503
            if mode == "limited":
                assert response.headers["retry-after"] == "2"

    asyncio.run(run())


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


def test_field_startup_waits_for_the_first_sse_snapshot() -> None:
    script = (Path(__file__).parents[1] / "src/kotiki/web/app.js").read_text()
    startup = script.rsplit("void restoreSession();", 1)[1]
    assert re.search(
        r"\A\s*if \(liveFieldEnabled\) \{\s*connectFieldStream\(\);", startup
    )
    assert re.search(r"else \{\s*startFieldPolling\(\);", startup)

    stream = script.split("function connectFieldStream()", 1)[1].split(
        'joinForm.addEventListener("submit"', 1
    )[0]
    opening = stream.split("stream.onopen =", 1)[1].split("stream.onmessage", 1)[0]
    assert "refreshField" not in opening
    assert 'stream.addEventListener("snapshot-required", refreshField);' in stream
    assert "startFieldPolling();" in stream.split("stream.onerror", 1)[1]


def test_sending_browser_waits_for_an_accepted_field_update() -> None:
    script = (Path(__file__).parents[1] / "src/kotiki/web/app.js").read_text()
    placement = script.split("const placedCat = await response.json();", 1)[1]
    placement = placement.split("joinStatus.textContent", 1)[0]
    assert 'response.headers.get("X-Field-Update-Published") !== "true"' in placement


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
