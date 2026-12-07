# 0020. Select Python quality tools

## Status

Accepted

## Date

2026-12-06

## Context

[ADR 0012](0012-code-quality-gates-block-a-merge.md) defines the checks for
commits and merges. The Python stack needs tools for those checks.

## Decision

Use Ruff for formatting and linting, mypy for type checks, Bandit for source
security checks, and pip-audit for dependency advisories. Run pytest with
pytest-cov and require at least 90% line coverage for application code. Run
tests without external network calls.

## Alternatives considered

- Run checks only on CI. Contributors would get feedback after pushing, and
  local verification would differ from the required CI jobs.

## Consequences

Developers and CI run the same Docker-backed `make test` and `make lint`
targets. The dependency audit requires access to advisory data.
