# 0018. Use Python and FastAPI for the game

## Status

Accepted

## Date

2026-12-06

## Context

The game needs a small HTTP service for player sessions, placements, and field
snapshots. The browser draws the board on a canvas.

## Decision

Use Python 3.15 with FastAPI and Uvicorn. Resolve Python dependencies with `uv`
and commit `uv.lock`. Serve the HTML, CSS, and JavaScript from the application.
Run builds and development commands through Docker and `make` as specified by
[ADR 0009](0009-everything-runs-in-docker.md).

## Alternatives considered

- Use a separate frontend build. The first release needs one interactive page.

## Consequences

The application serves the page and API from one origin. Local and CI builds
install the same resolved dependencies.
