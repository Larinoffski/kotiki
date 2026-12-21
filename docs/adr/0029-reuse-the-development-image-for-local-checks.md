# 0029. Reuse the development image for local checks

## Status

Accepted

## Date

2026-12-20

## Context

Lint and test runs rebuilt the application image even when a change touched
only a source file. The dev app already mounts the checkout read-only under
[ADR 0024](0024-live-source-mounts-for-development.md). CI also needs to
verify the contents and dependencies of the image it builds.

## Decision

Default `make lint` to `dev`. Run it with `docker compose exec` in the
running app, using mounted sources and lint configuration and the tools
installed in the image. Preserve the image build for `make lint ENV=test`
and other explicitly selected environments. Give `pip-audit` a private cache
per container user so repeated runs can reuse audit results from the same
container without relying on a shared cache directory.

Default `make test` to `test`. Locally, start a one-off app container from the
development image with the same read-only source mounts and the dedicated
test database settings. The database and role checks remain the entry point
before migrations and test collection, as defined in
[ADR 0027](0027-isolate-database-tests-from-the-application.md). CI builds
from its checkout and tests the source packaged in the resulting image.

This extends the source-mount exception in ADR 0024 to local tests with
`ENV=test`.

## Alternatives considered

- Build on every local check. This tests the packaged source on each run and
  adds image build overhead to source-only edits.
- Run tests with `exec` inside the game process's container. This would
  require supplying the isolated database settings to a container already
  configured for the application database. A one-off container gives the
  test invocation its own configuration and lifecycle.
- Mount the checkout in CI as well. This would bypass verification of the
  source packaged by the Dockerfile.

## Consequences

Source-only edits can be linted and tested against the existing development
image. Local lint requires a running dev app. Changes to the image definition
or dependency versions require a new build so local checks use those versions.
CI continues to validate the image built from the submitted revision.
