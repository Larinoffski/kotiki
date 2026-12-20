"""Clear the local development field after a load run."""

import asyncio
import os

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from kotiki.broadcast import BroadcastHub
from kotiki.database import database_url_from_environment
from kotiki.models import cats


async def clear_and_notify(engine: AsyncEngine, broadcast: BroadcastHub | None) -> int:
    async with engine.begin() as connection:
        result = await connection.execute(delete(cats))

    if broadcast is not None and not await broadcast.publish("field", {}):
        raise SystemExit("Field cleared, but the hub did not accept the update.")

    return result.rowcount


async def main() -> None:
    if os.environ.get("APP_ENV") != "dev" or os.environ.get("DB_HOST") != "db":
        raise SystemExit("Field reset requires the local development stack.")

    hub_url = os.environ.get("HUB_URL")
    hub_token = os.environ.get("HUB_PUBLISH_TOKEN")
    if bool(hub_url) != bool(hub_token):
        raise SystemExit("HUB_URL and HUB_PUBLISH_TOKEN must be configured together.")

    engine = create_async_engine(database_url_from_environment())
    broadcast = BroadcastHub(hub_url, hub_token) if hub_url and hub_token else None
    try:
        deleted = await clear_and_notify(engine, broadcast)
    finally:
        if broadcast is not None:
            await broadcast.aclose()
        await engine.dispose()

    print(f"Cleared {deleted} cells.")


if __name__ == "__main__":
    asyncio.run(main())
