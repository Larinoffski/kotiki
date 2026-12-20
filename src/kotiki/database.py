"""Database connection configuration."""

import os
from collections.abc import Mapping

from sqlalchemy import URL


def isolated_test_database_environment(
    environment: Mapping[str, str],
) -> dict[str, str]:
    """Require explicit credentials separate from the application's database."""
    if environment.get("APP_ENV", "dev") not in {"dev", "test"}:
        raise ValueError("Database tests are only supported in dev and test")

    overrides = {"APP_ENV": "test"}
    for key in ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"):
        test_key = f"TEST_{key}"
        test_value = environment.get(test_key)
        if not test_value:
            raise ValueError(f"{test_key} must be set before running database tests")
        if not environment.get(key):
            raise ValueError(f"{key} must identify the application connection")
        if environment[key] == test_value:
            raise ValueError(f"{test_key} must differ from {key}")
        overrides[key] = test_value
    return overrides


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
