# 0014. Shared Compose definition

## Status

Accepted

## Date

2026-12-06

## Context

The environments use the same services and builds, and the per-environment
Compose overlays are empty.

## Decision

Use one `compose.yaml` for all environments. Select the environment through
`make`, with `dev` as the default.

## Alternatives considered

- Keep overlays that would only be useful once service definitions diverge.

## Consequences

CI validates the shared definition for each environment selector. A production
override can be considered when deployment requires it.
