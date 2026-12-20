"""Provision and verify an isolated test database on the local PostgreSQL server."""

import asyncio
import os
from collections.abc import Mapping

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from kotiki.database import (
    database_url_from_environment,
    isolated_test_database_environment,
)

ROLE_IS_UNPRIVILEGED = text("""
    SELECT rolcanlogin
       AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication
                OR rolbypassrls)
       AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = pg_roles.oid)
    FROM pg_roles WHERE rolname = :role
""")

DATABASE_OWNER = text(
    "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = :database"
)

APPLICATION_CONNECT = text("""
    SELECT EXISTS (
        SELECT FROM pg_database
        WHERE datname = :database
          AND has_database_privilege(CAST(:role AS name), oid, 'CONNECT')
    )
""")


async def role_is_unprivileged(connection: AsyncConnection, role: str) -> bool | None:
    return await connection.scalar(ROLE_IS_UNPRIVILEGED, {"role": role})


async def verify_database(
    test_environment: Mapping[str, str], application_database: str
) -> None:
    """Verify the real connection before any tests or migrations can write."""
    engine = create_async_engine(
        database_url_from_environment(test_environment), hide_parameters=True
    )
    role = test_environment["POSTGRES_USER"]
    database = test_environment["POSTGRES_DB"]
    try:
        async with engine.connect() as connection:
            identity = (
                await connection.execute(
                    text("SELECT current_database(), session_user")
                )
            ).one()
            owner = await connection.scalar(DATABASE_OWNER, {"database": database})
            if tuple(identity) != (database, role) or owner != role:
                raise ValueError(
                    "The test connection must use its own database and role"
                )
            if not await role_is_unprivileged(connection, role):
                raise ValueError("The test role must be an unprivileged login")
            if await connection.scalar(
                APPLICATION_CONNECT, {"role": role, "database": application_database}
            ):
                raise ValueError(
                    "The test role can connect to the application database"
                )
    finally:
        await engine.dispose()


async def prepare_database(environment: Mapping[str, str]) -> None:
    """Create the test database and restrict access to the application database."""
    overrides = isolated_test_database_environment(environment)
    role = overrides["POSTGRES_USER"]
    database = overrides["POSTGRES_DB"]
    password = overrides["POSTGRES_PASSWORD"]
    application_database = environment["POSTGRES_DB"]
    engine = create_async_engine(
        database_url_from_environment(environment),
        isolation_level="AUTOCOMMIT",
        hide_parameters=True,
    )
    try:
        async with engine.connect() as connection:
            await connection.execute(
                text("SELECT pg_advisory_lock(hashtext('kotiki:prepare-test-db'))")
            )
            role_exists = await role_is_unprivileged(connection, role)
            if role_exists is False:
                raise ValueError("The configured test role has elevated privileges")
            owner = await connection.scalar(DATABASE_OWNER, {"database": database})
            if owner is not None and owner != role:
                raise ValueError("The configured test database has a different owner")

            if role_exists is None:
                create_role = await connection.scalar(
                    text(
                        "SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', "
                        "CAST(:role AS text), CAST(:password AS text))"
                    ),
                    {"role": role, "password": password},
                )
                await connection.exec_driver_sql(create_role)
            if owner is None:
                create_database = await connection.scalar(
                    text(
                        "SELECT format('CREATE DATABASE %I OWNER %I', "
                        "CAST(:database AS text), CAST(:role AS text))"
                    ),
                    {"database": database, "role": role},
                )
                await connection.exec_driver_sql(create_database)

            retain_app_access = await connection.scalar(
                text(
                    "SELECT format('GRANT CONNECT ON DATABASE %I TO CURRENT_USER', "
                    "CAST(:database AS text))"
                ),
                {"database": application_database},
            )
            await connection.exec_driver_sql(retain_app_access)
            revoke_public = await connection.scalar(
                text(
                    "SELECT format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', "
                    "CAST(:database AS text))"
                ),
                {"database": application_database},
            )
            await connection.exec_driver_sql(revoke_public)
            revoke_role = await connection.scalar(
                text(
                    "SELECT format('REVOKE CONNECT ON DATABASE %I FROM %I', "
                    "CAST(:database AS text), CAST(:role AS text))"
                ),
                {"database": application_database, "role": role},
            )
            await connection.exec_driver_sql(revoke_role)
    finally:
        await engine.dispose()

    await verify_database(dict(environment) | overrides, application_database)


if __name__ == "__main__":
    try:
        asyncio.run(prepare_database(os.environ))
    except ValueError as error:
        raise SystemExit(str(error)) from None
    except OSError, SQLAlchemyError:
        raise SystemExit("Could not prepare the PostgreSQL test database") from None
