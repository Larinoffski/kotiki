# 0016. Required status checks for main

## Status

Accepted

## Date

2026-12-06

## Context

[ADR 0012](0012-code-quality-gates-block-a-merge.md) requires `lint` and
`test` to block merges. The initial list in
[ADR 0013](0013-main-changes-land-through-squash-merged-prs.md) covers checks
available before the application stack is configured.

## Decision

Require `secrets`, `pr-title`, and the `compose` check for each environment
defined in [ADR 0006](0006-ci-runs-the-test-environment.md). Add `lint` and
`test` to the required checks after both jobs have passed on GitHub Actions
with the application stack configured. This decision replaces the required
status check list in ADR 0013.

## Alternatives considered

- Require `lint` and `test` during bootstrap. The jobs cannot pass while the
  corresponding Makefile targets are stubs.

## Consequences

The initial ruleset can use the checks available on the scaffold. When the
application stack is configured, update `scripts/github/ruleset-main.json`
with `lint` and `test` and apply it with `scripts/github/setup.sh`.
