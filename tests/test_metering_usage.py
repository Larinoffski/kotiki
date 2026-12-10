"""Usage reads from the metering API."""

import asyncio
from datetime import UTC, datetime

import httpx
import pytest

from kotiki.metering_usage import MeteringUsageClient

FROM = datetime(2026, 12, 9, tzinfo=UTC)
TO = datetime(2026, 12, 10, tzinfo=UTC)


@pytest.mark.parametrize(
    ("granularity", "to", "buckets", "expected"),
    [
        (
            "hour",
            "2026-12-10T00:00:00Z",
            [
                {
                    "start": "2026-12-09T00:00:00Z",
                    "quantity": 9_007_199_254_740_993,
                    "events": 4,
                },
                {"start": "2026-12-09T01:00:00Z", "quantity": 7, "events": 7},
            ],
            9_007_199_254_741_000,
        ),
        (
            "day",
            "2026-12-11T00:00:00Z",
            [
                {"start": "2026-12-09T00:00:00Z", "quantity": 12, "events": 4},
                {"start": "2026-12-10T00:00:00Z", "quantity": 7, "events": 7},
            ],
            19,
        ),
    ],
)
@pytest.mark.parametrize("tenant_id", ["red", "blue"])
def test_usage_sums_quantity_for_the_requested_team_and_period(
    granularity: str,
    to: str,
    buckets: list[dict[str, object]],
    expected: int,
    tenant_id: str,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/v1/usage"
        assert request.headers["Authorization"] == "Bearer test-token"
        assert dict(request.url.params) == {
            "tenant_id": tenant_id,
            "meter": "cats_placed",
            "from": "2026-12-09T00:00:00Z",
            "to": to,
            "granularity": granularity,
        }
        return httpx.Response(
            200,
            json={
                "tenant_id": tenant_id,
                "meter": "cats_placed",
                "granularity": granularity,
                "from": "2026-12-09T00:00:00Z",
                "to": to,
                "buckets": buckets,
            },
        )

    async def read_usage() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reader = MeteringUsageClient("http://metering", "test-token", client=client)
            assert (
                await reader.total_quantity(
                    tenant_id=tenant_id,
                    from_=FROM,
                    to=datetime.fromisoformat(to),
                    granularity=granularity,
                )
                == expected
            )

    asyncio.run(read_usage())


def test_usage_with_no_buckets_has_zero_quantity() -> None:
    async def read_usage() -> None:
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200,
                    json={
                        "tenant_id": "red",
                        "meter": "cats_placed",
                        "granularity": "day",
                        "from": "2026-12-09T00:00:00Z",
                        "to": "2026-12-10T00:00:00Z",
                        "buckets": [],
                    },
                )
            )
        )
        async with client:
            reader = MeteringUsageClient("http://metering", "test-token", client=client)
            assert (
                await reader.total_quantity(
                    tenant_id="red", from_=FROM, to=TO, granularity="day"
                )
                == 0
            )

    asyncio.run(read_usage())


def test_usage_http_error_is_propagated() -> None:
    async def read_usage() -> None:
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    503,
                    headers={"Retry-After": "1"},
                    json={
                        "error": {
                            "code": "store_unavailable",
                            "message": "database unavailable",
                            "details": [],
                        }
                    },
                )
            )
        )
        async with client:
            reader = MeteringUsageClient("http://metering", "test-token", client=client)
            with pytest.raises(httpx.HTTPStatusError) as error:
                await reader.total_quantity(
                    tenant_id="red", from_=FROM, to=TO, granularity="day"
                )
            assert error.value.response.status_code == 503

    asyncio.run(read_usage())


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {},
        {"buckets": None},
        {"buckets": [None]},
        {"buckets": [{"start": "2026-12-09T00:00:00Z"}]},
        {"buckets": [{"quantity": True}]},
        {"buckets": [{"quantity": 1.5}]},
    ],
)
def test_malformed_usage_response_is_not_counted_as_zero(payload: object) -> None:
    async def read_usage() -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload)

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            reader = MeteringUsageClient("http://metering", "test-token", client=client)
            with pytest.raises(ValueError):
                await reader.total_quantity(
                    tenant_id="red", from_=FROM, to=TO, granularity="day"
                )

    asyncio.run(read_usage())
