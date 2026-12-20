# 0025. Declare Pydantic as a direct dependency

## Status

Accepted

## Date

2026-12-19

## Context

[ADR 0018](0018-use-python-and-fastapi-for-the-game.md) establishes FastAPI as
the game API framework. Kotiki imports Pydantic to validate API inputs and
metering events and define API response schemas. FastAPI currently brings
Pydantic in as a transitive dependency.

## Decision

Declare Pydantic 2 as a direct runtime dependency. Set the lower bound to
2.14.4, the version already recorded in `uv.lock`.

## Alternatives considered

- Rely on FastAPI to install Pydantic. This leaves Kotiki's own dependency on
  the Pydantic 2 API implicit.

## Consequences

Dependency resolution enforces Kotiki's Pydantic version range alongside
FastAPI's requirements. The existing locked version satisfies both.
