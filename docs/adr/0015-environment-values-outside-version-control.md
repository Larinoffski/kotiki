# 0015. Environment values outside version control

## Status

Accepted

## Date

2026-12-06

## Context

Each environment needs its own values. A fresh checkout needs a list of keys
and a way to validate Compose without credentials.

## Decision

Commit one `.env.example` template. Load `.env.<env>` by default and keep these
runtime files out of Git. Development may keep settings and credentials in the
same ignored file. Tests use fake credentials when needed. Inject staging and
production credentials from their respective deployment environments. Process
environment variables take precedence during Compose interpolation.


## Alternatives considered

- Commit settings per environment and maintain a second file for credentials.

## Consequences

Each environment provisions its own runtime values. CI can validate Compose
with the example file. Deployment jobs supply their environment's credentials.
