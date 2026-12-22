"""ASGI application entry point."""

import asyncio
import os
import re
from collections.abc import AsyncGenerator, Callable, Coroutine
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from hashlib import sha256
from html import escape
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4, uuid7

import httpx
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from starlette.middleware.base import RequestResponseEndpoint

from kotiki.broadcast import SSE_MEDIA_TYPE, BroadcastHub, BroadcastTopic, stream_events
from kotiki.config import BoardSettings
from kotiki.database import database_url_from_environment
from kotiki.kafka_sender import create_kafka_producer, kafka_publisher
from kotiki.leaderboard import Leaderboard, LeaderboardPeriod, LeaderboardSnapshot
from kotiki.metering import CatPlacementEvent, metering_subject_id
from kotiki.metering_sender import MeteringSender
from kotiki.metering_usage import MeteringUsageClient
from kotiki.metrics import PROMETHEUS_CONTENT_TYPE, GameMetrics
from kotiki.models import cats, kafka_outbox, outbox, players

SESSION_COOKIE_NAME = "kotiki_session"
SESSION_TTL_SECONDS = 86_400
PLAYER_NAME_PATTERN = re.compile(r"[A-Za-z0-9_.:-]{1,32}")
WEB_DIR = Path(__file__).parent / "web"
SCRIPT_VERSION = sha256((WEB_DIR / "app.js").read_bytes()).hexdigest()[:16]


class SessionInput(BaseModel):
    """Validated input for joining a team."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=32)
    team: Literal["red", "blue"]

    @field_validator("name")
    @classmethod
    def validate_name(cls, name: str) -> str:
        if PLAYER_NAME_PATTERN.fullmatch(name) is None:
            raise ValueError("Name contains unsupported characters")
        return name


class CatColor(StrEnum):
    """Supported cat colors, shared with the canvas palette."""

    CORAL = "#ff595e"
    GOLD = "#ffca3a"
    LIME = "#8ac926"
    BLUE = "#1982c4"
    PURPLE = "#6a4c93"


class PlacementInput(BaseModel):
    """Validated coordinates and color for one cat placement."""

    model_config = ConfigDict(extra="forbid")

    x: StrictInt
    y: StrictInt
    color: CatColor


class CatSnapshot(BaseModel):
    """Public fields for one occupied cell."""

    x: int
    y: int
    color: CatColor
    team: Literal["red", "blue"]


class FieldSnapshot(BaseModel):
    """Sparse board snapshot and its configured dimensions."""

    board_size: int = Field(serialization_alias="N")
    cell_pixels: int = Field(serialization_alias="k")
    cats: list[CatSnapshot]


class JsonRequestRoute(APIRoute):
    """Reject non-JSON bodies before FastAPI parses typed request models."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original_handler = super().get_route_handler()

        async def route_handler(request: Request) -> Response:
            content_type = request.headers.get("content-type", "")
            media_type = content_type.split(";", maxsplit=1)[0].strip().lower()
            if media_type != "application/json":
                raise HTTPException(
                    status_code=415,
                    detail="Content-Type must be application/json",
                )
            return await original_handler(request)

        return route_handler


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncGenerator[None]:
    """Create and dispose the shared database engine with the app process."""
    event_transport = os.environ.get("KOTIKI_EVENT_TRANSPORT", "http")
    if event_transport not in {"http", "kafka"}:
        raise ValueError("KOTIKI_EVENT_TRANSPORT must be http or kafka")
    kafka_bootstrap_servers = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "")
    if event_transport == "kafka" and not kafka_bootstrap_servers:
        raise ValueError("KAFKA_BOOTSTRAP_SERVERS is required in Kafka mode")
    application.state.event_transport = event_transport
    application.state.engine = create_async_engine(database_url_from_environment())
    application.state.app_env = os.environ.get("APP_ENV", "dev")
    application.state.board_settings = BoardSettings.from_environment(os.environ)
    application.state.leaderboard = None
    application.state.broadcast = None
    application.state.game_metrics = (
        GameMetrics(application.state.engine)
        if os.environ.get("KOTIKI_METRICS_ENABLED") == "1"
        else None
    )
    hub_url = os.environ.get("HUB_URL")
    hub_token = os.environ.get("HUB_PUBLISH_TOKEN")
    metering_url = os.environ.get("METERING_URL")
    metering_token = os.environ.get("METERING_TOKEN")
    broadcast: BroadcastHub | None = None
    sender: MeteringSender | None = None
    sender_task: asyncio.Task[None] | None = None
    try:
        if bool(hub_url) != bool(hub_token):
            raise ValueError(
                "HUB_URL and HUB_PUBLISH_TOKEN must be configured together"
            )
        if bool(metering_url) != bool(metering_token):
            raise ValueError(
                "METERING_URL and METERING_TOKEN must be configured together"
            )
        if hub_url and hub_token:
            broadcast = BroadcastHub(hub_url, hub_token)
            application.state.broadcast = broadcast
        if metering_url and metering_token:

            async def notify_leaderboard() -> None:
                if broadcast is not None:
                    leaderboard.invalidate()
                    await broadcast.publish("leaderboard", {})

            sender = MeteringSender(
                application.state.engine,
                metering_url,
                metering_token,
                on_delivered=notify_leaderboard if broadcast is not None else None,
            )
            application.state.metering_sender = sender
            leaderboard = Leaderboard(
                MeteringUsageClient(metering_url, metering_token, client=sender.client)
            )
            application.state.leaderboard = leaderboard
            if event_transport == "http":
                sender_task = asyncio.create_task(
                    sender.run(), name="metering-outbox-sender"
                )
        if event_transport == "kafka":
            async with kafka_publisher(
                application.state.engine,
                kafka_bootstrap_servers,
                create_kafka_producer,
                metrics=application.state.game_metrics,
            ):
                yield
        else:
            yield
    finally:
        if sender_task is not None:
            sender_task.cancel()
            try:
                await sender_task
            except asyncio.CancelledError:
                pass
            except RuntimeError:
                pass
        if sender is not None:
            await sender.aclose()
        if broadcast is not None:
            await broadcast.aclose()
        engine: AsyncEngine = application.state.engine
        await engine.dispose()


app = FastAPI(lifespan=lifespan)
session_router = APIRouter(prefix="/api", route_class=JsonRequestRoute)


@app.middleware("http")
async def add_security_headers(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    """Set browser security headers on API responses and page assets."""
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.get("/", response_class=HTMLResponse)
async def canvas_page(request: Request) -> HTMLResponse:
    """Serve the browser game and its backend-defined color palette."""
    page = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    palette = "\n".join(
        f'<option value="{escape(color.value)}">{escape(color.name.title())}</option>'
        for color in CatColor
    )
    page = page.replace("<!-- COLOR_OPTIONS -->", palette)
    broadcast_enabled = getattr(request.app.state, "broadcast", None) is not None
    page = page.replace(
        "{{ BROADCAST_STATUS }}", "enabled" if broadcast_enabled else "disabled"
    )
    return HTMLResponse(
        page.replace("{{ SCRIPT_VERSION }}", SCRIPT_VERSION),
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/api/events/{topic}", response_class=StreamingResponse)
async def relay_events(topic: BroadcastTopic, request: Request) -> StreamingResponse:
    """Relay the hub's SSE stream on the game's origin."""
    broadcast: BroadcastHub | None = getattr(request.app.state, "broadcast", None)
    if broadcast is None:
        raise HTTPException(status_code=503, detail="Broadcast is disabled")
    try:
        upstream = await broadcast.open_stream(
            topic, request.headers.get("Last-Event-ID", "")
        )
    except httpx.RequestError as error:
        raise HTTPException(
            status_code=503, detail="Broadcast is unavailable"
        ) from error

    media_type = upstream.headers.get("Content-Type", "").split(";", maxsplit=1)[0]
    if upstream.status_code != 200 or media_type.strip().lower() != SSE_MEDIA_TYPE:
        retry_after = upstream.headers.get("Retry-After", "1")
        await upstream.aclose()
        raise HTTPException(
            status_code=503,
            detail="Broadcast is unavailable",
            headers={"Retry-After": retry_after},
        )

    return StreamingResponse(
        stream_events(upstream),
        media_type=SSE_MEDIA_TYPE,
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@app.get("/assets/{asset_name}")
async def web_asset(asset_name: Literal["app.js", "app.css"]) -> FileResponse:
    """Serve the small, fixed set of browser assets."""
    return FileResponse(WEB_DIR / asset_name)


@app.get("/healthz")
async def health_check() -> dict[str, str]:
    """Report that the application process is ready to serve requests."""
    return {"status": "ok"}


@app.get("/metrics", include_in_schema=False)
async def read_metrics(request: Request) -> Response:
    """Expose opted-in game metrics for Prometheus."""
    metrics: GameMetrics | None = getattr(request.app.state, "game_metrics", None)
    if metrics is None:
        raise HTTPException(status_code=404, detail="Metrics are disabled")
    try:
        async with asyncio.timeout(2):
            body = await metrics.exposition()
    except TimeoutError, SQLAlchemyError:
        raise HTTPException(
            status_code=503, detail="Game metrics are unavailable"
        ) from None
    return Response(body, media_type=PROMETHEUS_CONTENT_TYPE)


@app.get(
    "/api/leaderboard",
    responses={
        502: {"description": "Metering usage is unavailable"},
        503: {"description": "Metering is disabled"},
    },
)
async def read_leaderboard(
    request: Request, period: LeaderboardPeriod
) -> LeaderboardSnapshot:
    """Return cat placements by team for the current UTC hour, day, or week.

    Weeks start on Monday at 00:00 UTC.
    """
    leaderboard: Leaderboard | None = getattr(request.app.state, "leaderboard", None)
    if leaderboard is None:
        raise HTTPException(status_code=503, detail="Metering is disabled")
    try:
        teams = await leaderboard.current(period)
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(
            status_code=502, detail="Metering usage is unavailable"
        ) from error
    return LeaderboardSnapshot(period=period, teams=teams)


async def find_current_session(request: Request) -> dict[str, str] | None:
    session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if session_cookie is None:
        return None
    try:
        session_id = UUID(session_cookie)
    except ValueError:
        return None

    engine: AsyncEngine = request.app.state.engine
    async with engine.connect() as connection:
        result = await connection.execute(
            select(players.c.name, players.c.team).where(
                players.c.id == session_id,
                players.c.session_expires_at > func.now(),
            )
        )
        player = result.mappings().one_or_none()
    if player is None:
        return None
    return {"name": player["name"], "team": player["team"]}


@app.get("/api/session", responses={401: {"description": "No valid player session"}})
async def read_session(request: Request, response: Response) -> dict[str, str]:
    """Return the name and team associated with the current session cookie."""
    player = await find_current_session(request)
    if player is None:
        raise HTTPException(
            status_code=401,
            detail="A valid session is required",
            headers={"Cache-Control": "no-store"},
        )
    response.headers["Cache-Control"] = "no-store"
    return player


@session_router.post("/session")
async def create_session(
    payload: SessionInput, request: Request, response: Response
) -> dict[str, str]:
    """Create or resume a short-lived anonymous player session."""
    existing = await find_current_session(request)
    if existing is not None:
        if existing["name"] != payload.name or existing["team"] != payload.team:
            raise HTTPException(
                status_code=409,
                detail="This session is already assigned to another identity",
            )
        response.headers["Cache-Control"] = "no-store"
        return existing

    session_id = uuid4()
    expires_at = datetime.now(UTC) + timedelta(seconds=SESSION_TTL_SECONDS)
    engine: AsyncEngine = request.app.state.engine
    async with engine.begin() as connection:
        await connection.execute(
            insert(players).values(
                id=session_id,
                name=payload.name,
                team=payload.team,
                session_expires_at=expires_at,
            )
        )

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=str(session_id),
        max_age=SESSION_TTL_SECONDS,
        path="/api",
        secure=request.app.state.app_env in {"staging", "production"},
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    response.status_code = 201
    return {"name": payload.name, "team": payload.team}


@session_router.post("/cats")
async def place_cat(
    payload: PlacementInput, request: Request, response: Response
) -> dict[str, int | str]:
    """Place or replace a cat on the shared board."""
    board_size = request.app.state.board_settings.board_size
    if not 0 <= payload.x < board_size or not 0 <= payload.y < board_size:
        raise HTTPException(status_code=422, detail="Coordinates are outside the board")

    session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    try:
        player_id = UUID(session_cookie) if session_cookie is not None else None
    except ValueError:
        player_id = None
    if player_id is None:
        raise HTTPException(status_code=401, detail="A valid session is required")

    kafka_enabled = request.app.state.event_transport == "kafka"
    engine: AsyncEngine = request.app.state.engine
    async with engine.begin() as connection:
        player = (
            (
                await connection.execute(
                    select(
                        players.c.team,
                        players.c.session_expires_at,
                        players.c.last_placed_at,
                    )
                    .where(players.c.id == player_id)
                    .with_for_update()
                )
            )
            .mappings()
            .one_or_none()
        )
        if player is None:
            raise HTTPException(status_code=401, detail="A valid session is required")

        database_now: datetime = (
            await connection.execute(select(func.clock_timestamp()))
        ).scalar_one()
        if player["session_expires_at"] <= database_now:
            raise HTTPException(status_code=401, detail="A valid session is required")

        last_placed_at = player["last_placed_at"]
        if last_placed_at is not None and last_placed_at > database_now - timedelta(
            seconds=1
        ):
            raise HTTPException(
                status_code=429,
                detail="Placement cooldown is active",
                headers={"Retry-After": "1"},
            )

        event_id = uuid7()
        metering_event = CatPlacementEvent(
            event_id=event_id,
            tenant_id=player["team"],
            subject_id=metering_subject_id(player_id),
            meter="cats_placed",
            quantity=1,
            occurred_at=database_now,
        )
        update_data: dict[str, int | str] = {
            "x": payload.x,
            "y": payload.y,
            "color": payload.color.value,
            "team": player["team"],
        }
        placement = pg_insert(cats).values(
            x=payload.x,
            y=payload.y,
            color=payload.color.value,
            team=player["team"],
            player_id=player_id,
            event_id=event_id,
            placed_at=database_now,
        )
        await connection.execute(
            placement.on_conflict_do_update(
                index_elements=[cats.c.x, cats.c.y],
                set_={
                    "color": payload.color.value,
                    "team": player["team"],
                    "player_id": player_id,
                    "event_id": placement.excluded.event_id,
                    "placed_at": placement.excluded.placed_at,
                },
            )
        )
        if kafka_enabled:
            await connection.execute(
                insert(kafka_outbox).values(
                    event_id=event_id,
                    topic="cat.placed",
                    partition_key=player["team"],
                    payload=metering_event.model_dump(mode="json") | update_data,
                )
            )
        else:
            await connection.execute(
                insert(outbox).values(**metering_event.model_dump())
            )
        await connection.execute(
            update(players)
            .where(players.c.id == player_id)
            .values(last_placed_at=func.clock_timestamp())
        )

    metrics: GameMetrics | None = getattr(request.app.state, "game_metrics", None)
    if metrics is not None:
        metrics.record_placement(player["team"])

    broadcast: BroadcastHub | None = getattr(request.app.state, "broadcast", None)
    if (
        not kafka_enabled
        and broadcast is not None
        and await broadcast.publish("field", update_data)
    ):
        response.headers["X-Field-Update-Published"] = "true"
    response.headers["Cache-Control"] = "no-store"
    return update_data


@app.get("/api/field", response_model=FieldSnapshot)
async def read_field(request: Request, response: Response) -> FieldSnapshot:
    """Return occupied cells as a sparse public snapshot."""
    engine: AsyncEngine = request.app.state.engine
    async with engine.connect() as connection:
        result = await connection.execute(
            select(cats.c.x, cats.c.y, cats.c.color, cats.c.team).order_by(
                cats.c.y, cats.c.x
            )
        )
        cells = [CatSnapshot(**row) for row in result.mappings()]

    settings: BoardSettings = request.app.state.board_settings
    response.headers["Cache-Control"] = "no-store"
    return FieldSnapshot(
        board_size=settings.board_size,
        cell_pixels=settings.cell_pixels,
        cats=cells,
    )


app.include_router(session_router)
