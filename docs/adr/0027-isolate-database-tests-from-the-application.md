# 0027. Isolate database tests from the application

## Status

Accepted

## Date

2026-12-20

## Context

Database tests clear and seed tables. Running pytest inside the application
container previously reused the application's PostgreSQL connection.

## Decision

Use a separate database and an unprivileged login on the project's PostgreSQL
server. Require explicit test credentials and verify the effective database,
role and access to the application database before running test migrations
or collecting tests.

Provision the database with an explicit Make target. Replace the default
`PUBLIC` database connection grant with an explicit grant for the application
role, preserving grants already made to other roles.

## Alternatives considered

Use a separate PostgreSQL container for each test invocation. A separate
database and restricted role provide the required protection within the
existing local Compose project.

## Consequences

An application container without the isolated connection settings fails before
pytest can modify data. CI provisions a fresh test database. Local users
prepare their test database once and can reuse it across runs.
