# 0019. Store game state in PostgreSQL

## Status

Accepted

## Date

2026-12-06

## Context

Players share one board and can place cats on occupied cells. The metering
integration will need to persist an event with the placement that produced it.

## Decision

Store player and board state in PostgreSQL. Use SQLAlchemy Core with `asyncpg`
for application queries and Alembic for schema migrations. Run persistence tests
against PostgreSQL using the test environment.

## Alternatives considered

- Store the board in memory. A restart loses game state, and a later outbox
  would need a separate persistence mechanism.

## Consequences

The application can update game state and later add its outbox in one database
transaction. Compose must start PostgreSQL and apply the schema before serving
requests that depend on it.
