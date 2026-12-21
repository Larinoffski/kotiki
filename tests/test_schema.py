import asyncio
import subprocess
import sys

from sqlalchemy import inspect
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from kotiki.database import database_url_from_environment
from kotiki.models import metadata


def test_migrations_create_game_tables_and_are_idempotent() -> None:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)

    async def inspect_schema() -> dict[str, object]:
        engine = create_async_engine(database_url_from_environment())
        async with engine.connect() as connection:

            def read_schema(sync_connection: Connection) -> dict[str, object]:
                schema = inspect(sync_connection)
                return {
                    "tables": set(schema.get_table_names()),
                    "players": sorted(
                        column["name"] for column in schema.get_columns("players")
                    ),
                    "cats": sorted(
                        column["name"] for column in schema.get_columns("cats")
                    ),
                    "outbox": sorted(
                        column["name"] for column in schema.get_columns("outbox")
                    ),
                    "kafka_outbox": sorted(
                        column["name"] for column in schema.get_columns("kafka_outbox")
                    ),
                    "cat_primary_key": sorted(
                        schema.get_pk_constraint("cats")["constrained_columns"]
                    ),
                    "outbox_primary_key": sorted(
                        schema.get_pk_constraint("outbox")["constrained_columns"]
                    ),
                    "kafka_outbox_primary_key": sorted(
                        schema.get_pk_constraint("kafka_outbox")["constrained_columns"]
                    ),
                    "cat_foreign_keys": schema.get_foreign_keys("cats"),
                }

            result = await connection.run_sync(read_schema)
        await engine.dispose()
        return result

    schema = asyncio.run(inspect_schema())

    game_tables = {"players", "cats", "outbox", "kafka_outbox"}
    assert game_tables | {"alembic_version"} <= schema["tables"]
    assert schema["players"] == [
        "id",
        "last_placed_at",
        "name",
        "session_expires_at",
        "team",
    ]
    assert schema["cats"] == [
        "color",
        "event_id",
        "placed_at",
        "player_id",
        "team",
        "x",
        "y",
    ]
    assert schema["cat_primary_key"] == ["x", "y"]
    assert schema["outbox"] == [
        "attempts",
        "event_id",
        "meter",
        "occurred_at",
        "quantity",
        "status",
        "subject_id",
        "tenant_id",
    ]
    assert schema["outbox_primary_key"] == ["event_id"]
    assert schema["kafka_outbox"] == ["event_id", "partition_key", "payload", "topic"]
    assert schema["kafka_outbox_primary_key"] == ["event_id"]
    foreign_key = schema["cat_foreign_keys"][0]
    assert foreign_key["name"] == "fk_cats_player_id_players"
    assert foreign_key["constrained_columns"] == ["player_id"]
    assert foreign_key["referred_table"] == "players"
    assert foreign_key["referred_columns"] == ["id"]
    assert set(metadata.tables) == game_tables
