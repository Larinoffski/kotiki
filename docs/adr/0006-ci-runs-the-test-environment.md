# 0006. CI runs the test environment

## Status

Accepted

## Date

2026-11-28

## Context

All environments share a Compose definition (ADR 0014). CI runs application tests with test settings and fake credentials (ADR 0002).
## Decision

- Four environments: `dev`, `test`, `staging`, `production`. There is no `ci` environment.
- CI runs application tests under `ENV=test` and validates Compose for every environment selector.
- Environments are named by purpose, not by who runs them.

## Alternatives considered

- A `ci` environment next to `test`: the name describes the runner and becomes wrong as soon as the same stack runs anywhere else.
- `ci` instead of `test`: same naming problem.

## Consequences

CI can reuse the test environment on any runner. If CI later needs a different stack, a `ci` environment is added by a new ADR.
