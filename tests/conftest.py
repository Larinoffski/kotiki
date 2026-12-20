"""Require an isolated database before collecting integration tests."""

import asyncio
import os
import subprocess
import sys

import pytest
from prepare_database import verify_database
from sqlalchemy.exc import SQLAlchemyError

from kotiki.database import isolated_test_database_environment


def pytest_sessionstart() -> None:
    """Point the app and Alembic at the verified test database."""
    try:
        overrides = isolated_test_database_environment(os.environ)
        asyncio.run(
            verify_database(dict(os.environ) | overrides, os.environ["POSTGRES_DB"])
        )
    except ValueError as error:
        raise pytest.UsageError(str(error)) from None
    except OSError, SQLAlchemyError:
        raise pytest.UsageError(
            "Cannot connect to the isolated database. Run make test-db first."
        ) from None

    os.environ.update(overrides)
    for setting in ("HUB_URL", "HUB_PUBLISH_TOKEN", "METERING_URL", "METERING_TOKEN"):
        os.environ.pop(setting, None)
    try:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    except subprocess.CalledProcessError:
        raise pytest.UsageError(
            "Could not migrate the isolated test database"
        ) from None
