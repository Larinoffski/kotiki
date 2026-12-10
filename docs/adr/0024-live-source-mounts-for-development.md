# 0024. Mount the current workspace in the development app

## Status

Accepted

## Date

2026-12-10

## Context

The shared Compose definition builds the application into an image. Changes in
the checkout are therefore invisible to an already running application
container, and running tests from that container can exercise stale code.
Development needs to use the active checkout without creating replacement
containers for each test run.

## Decision

For the `dev` environment, add a Compose override that mounts application
source, tests, migrations, and Alembic configuration read-only into the
existing app service. Run Uvicorn with reload enabled for Python source and
JavaScript changes. Keep other environments image-based.

## Alternatives considered

- Build a new image after each change. This delays the edit and test cycle and
  requires repeated image builds.
- Use the separate tooling service for tests. It has a workspace mount but no
  application database dependency.

## Consequences

The running dev app reflects edits from the current checkout after reload.
Focused tests can run in that existing container against its installed dev
dependencies and configured database. Source mounts are read-only to prevent
the container from changing the checkout.

This is a development-only exception to the shared Compose definition in
[ADR 0014](0014-shared-compose-definition.md). Staging, production, and CI
continue to use the image built from the checkout.
