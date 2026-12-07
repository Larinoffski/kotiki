"""Database connection configuration."""

import os
from collections.abc import Mapping

from sqlalchemy import URL


def database_url_from_environment(
    environment: Mapping[str, str] | None = None,
) -> URL:
    """Build an async PostgreSQL URL from the container environment."""
    values = os.environ if environment is None else environment
    return URL.create(
        drivername="postgresql+asyncpg",
        username=values["POSTGRES_USER"],
        password=values["POSTGRES_PASSWORD"],
        host=values.get("DB_HOST", "db"),
        port=int(values.get("DB_PORT", "5432")),
        database=values["POSTGRES_DB"],
    )
