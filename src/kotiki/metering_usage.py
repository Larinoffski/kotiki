"""Read cat placement totals from the metering API."""

from datetime import UTC, datetime

import httpx


class MeteringUsageClient:
    """Read usage with an HTTP client managed by the caller."""

    def __init__(self, base_url: str, token: str, *, client: httpx.AsyncClient) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.client = client

    async def total_quantity(
        self, *, tenant_id: str, from_: datetime, to: datetime, granularity: str
    ) -> int:
        """Sum the returned bucket quantities for one team and UTC interval."""
        response = await self.client.get(
            f"{self.base_url}/v1/usage",
            headers={"Authorization": f"Bearer {self.token}"},
            params={
                "tenant_id": tenant_id,
                "meter": "cats_placed",
                "from": from_.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "to": to.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "granularity": granularity,
            },
        )
        response.raise_for_status()
        payload = response.json()
        buckets = payload.get("buckets") if isinstance(payload, dict) else None
        if not isinstance(buckets, list):
            # A malformed metering response is a data error, like the check below.
            raise ValueError("Metering usage response must contain a bucket list")  # noqa: TRY004

        total = 0
        for bucket in buckets:
            quantity = bucket.get("quantity") if isinstance(bucket, dict) else None
            if type(quantity) is not int:
                raise ValueError("Metering usage bucket quantity must be an integer")
            total += quantity
        return total
