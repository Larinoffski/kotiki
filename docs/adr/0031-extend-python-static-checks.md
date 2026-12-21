# 0031. Extend Python static checks

## Status

Accepted

## Date

2026-12-20

## Context

[ADR 0020](0020-select-python-quality-tools.md) establishes Ruff for linting
and formatting, mypy for type checking, and Bandit and pip-audit for security
checks. Additional tools can catch specific issues outside the current check
set. Overlapping rules would make their output harder to read.

## Decision

Keep Ruff as the primary linter and formatter. Run the following tools from
the same `make lint` target with focused settings:

- **Pylint** reports import cycles, unreachable code, and methods that only
  delegate to `super()` without adding behavior.
- **Flake8** reports the McCabe complexity check `C901` for functions that
  exceed a score of 15. Ruff's existing rules handle the common style and
  unused-import checks.
- **Pyright** runs in basic mode alongside strict mypy on the app and load
  tools. Its independent analysis provides a second check on type behavior,
  including constraints such as `LiteralString`.

## Alternatives considered

- Enable the full default rule sets for Pylint and Flake8. This would add
  style diagnostics already covered by Ruff and introduce new conventions
  unrelated to the selected checks.
- Replace mypy with Pyright. That would discard the existing strict baseline
  and make it harder to compare diagnostics during adoption.

## Consequences

Local and CI lint runs use the same checks. The development image includes
the additional tools and the Node.js runtime used by Pyright. The manual
[lint smoke check](../../README.md#lint-smoke-check) demonstrates a distinct
finding per tool and reports diagnostics that cross fixture boundaries.
