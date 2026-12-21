"""Current UTC leaderboard API contract tests."""

import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta, tzinfo

import httpx
import pytest

from kotiki import leaderboard, main
from kotiki.metering_usage import MeteringUsageClient


class FixedDatetime(datetime):
    current = datetime(2026, 12, 10, 13, 42, tzinfo=UTC)

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:
        return cls.current.astimezone(tz)


@asynccontextmanager
async def leaderboard_client(
    monkeypatch: pytest.MonkeyPatch,
    handle_usage: Callable[[httpx.Request], httpx.Response],
) -> AsyncGenerator[httpx.AsyncClient]:
    monkeypatch.setattr(leaderboard, "datetime", FixedDatetime)
    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(handle_usage)) as gohl,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="http://test"
        ) as client,
    ):
        usage = MeteringUsageClient("http://gohl.test", "test-token", client=gohl)
        monkeypatch.setattr(
            main.app.state, "leaderboard", leaderboard.Leaderboard(usage), raising=False
        )
        yield client


@pytest.mark.parametrize(
    ("period", "start", "end", "granularity"),
    [
        ("hour", "2026-12-10T13:00:00Z", "2026-12-10T14:00:00Z", "hour"),
        ("day", "2026-12-10T00:00:00Z", "2026-12-11T00:00:00Z", "day"),
        ("week", "2026-12-07T00:00:00Z", "2026-12-14T00:00:00Z", "day"),
    ],
)
def test_leaderboard_queries_both_teams_in_the_current_utc_period(
    monkeypatch: pytest.MonkeyPatch,
    period: str,
    start: str,
    end: str,
    granularity: str,
) -> None:
    queries: list[dict[str, str]] = []

    def handle_usage(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/usage"
        query = dict(request.url.params)
        queries.append(query)
        quantities = {"red": [2, 5], "blue": [3]}
        return httpx.Response(
            200,
            json={
                "buckets": [
                    {"quantity": quantity}
                    for quantity in quantities[query["tenant_id"]]
                ],
            },
        )

    async def request_leaderboard() -> httpx.Response:
        async with leaderboard_client(monkeypatch, handle_usage) as client:
            return await client.get("/api/leaderboard", params={"period": period})

    response = asyncio.run(request_leaderboard())

    assert response.status_code == 200
    assert response.json() == {"period": period, "teams": {"red": 7, "blue": 3}}
    assert sorted(queries, key=lambda query: query["tenant_id"]) == [
        {
            "tenant_id": team,
            "meter": "cats_placed",
            "from": start,
            "to": end,
            "granularity": granularity,
        }
        for team in ("blue", "red")
    ]


@pytest.mark.parametrize("refresh", ["ttl", "utc_boundary"])
def test_leaderboard_caches_success_until_expiry_or_the_next_period(
    monkeypatch: pytest.MonkeyPatch, refresh: str
) -> None:
    elapsed = 0.0
    monkeypatch.setattr(leaderboard, "monotonic", lambda: elapsed)
    calls = 0

    def handle_usage(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"buckets": [{"quantity": calls}]})

    async def check_cache() -> None:
        nonlocal elapsed
        async with leaderboard_client(monkeypatch, handle_usage) as client:
            first = await client.get("/api/leaderboard?period=hour")
            cached = await client.get("/api/leaderboard?period=hour")
            assert first.status_code == cached.status_code == 200
            assert cached.json() == first.json()
            assert calls == 2

            if refresh == "ttl":
                elapsed = leaderboard.CACHE_TTL_SECONDS
            else:
                monkeypatch.setattr(
                    FixedDatetime, "current", FixedDatetime.current + timedelta(hours=1)
                )
            refreshed = await client.get("/api/leaderboard?period=hour")
            assert refreshed.status_code == 200
            assert refreshed.json() != first.json()
            assert calls == 4

    asyncio.run(check_cache())


def test_leaderboard_retries_both_teams_after_partial_upstream_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    teams_requested: list[str] = []

    def handle_usage(request: httpx.Request) -> httpx.Response:
        team = request.url.params["tenant_id"]
        teams_requested.append(team)
        if team == "blue" and teams_requested.count(team) == 1:
            return httpx.Response(503, json={"detail": "Gohl unavailable"})
        return httpx.Response(200, json={"buckets": []})

    async def request_twice() -> None:
        async with leaderboard_client(monkeypatch, handle_usage) as client:
            failure = await client.get("/api/leaderboard?period=day")
            recovered = await client.get("/api/leaderboard?period=day")
            assert failure.status_code == 502
            assert failure.json() == {"detail": "Metering usage is unavailable"}
            assert recovered.status_code == 200
            assert recovered.json() == {"period": "day", "teams": {"red": 0, "blue": 0}}

    asyncio.run(request_twice())
    assert teams_requested.count("red") == 2
    assert teams_requested.count("blue") == 2


@pytest.mark.parametrize(("period", "status"), [("month", 422), ("week", 503)])
def test_leaderboard_rejects_invalid_periods_and_handles_disabled_metering(
    monkeypatch: pytest.MonkeyPatch, period: str, status: int
) -> None:
    monkeypatch.setattr(main.app.state, "leaderboard", None, raising=False)

    async def request() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="http://test"
        ) as client:
            return await client.get("/api/leaderboard", params={"period": period})

    assert asyncio.run(request()).status_code == status
