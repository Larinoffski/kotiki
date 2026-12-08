# 0022. Opt-in Gohl Compose include

## Status

Accepted

## Date

2026-12-08

## Context

Kotiki can run with Gohl's metering service for integration work, but the
default game stack must remain independent of that external service. ADR 0014
sets one shared base Compose definition. ADR 0015 keeps environment values and
credentials out of version control apart from a fake-value template.

## Decision

Keep `compose.yaml` as the shared default definition and add an opt-in
`compose.metering.yaml` that remotely includes Gohl's
`deploy/compose.include.yaml` at `v1.0.0`. The app connects to
`http://metering-app:8080` using `METERING_TOKEN`; starting the optional stack
explicitly requests `app`, `db`, and `metering-app`, without adding a Gohl
dependency to the base app service.

Pin `METERING_IMAGE` to a registry digest in `.env.example`. When updating the
Gohl release, update the remote include version and the image tag and digest
together. Required metering credentials are represented by clearly fake values
in `.env.example`; real credentials remain in ignored runtime environment
files or deployment secret stores, as required by ADR 0015.

## Alternatives considered

- Add Gohl to the base `compose.yaml`: rejected because the default Kotiki
  stack must not require the optional service or remote include.
- Use a local Gohl checkout: rejected because the opt-in integration should
  resolve the published, versioned Compose definition.

## Consequences

The default Compose targets remain unchanged. Developers can validate or start
the integrated stack with dedicated Make targets. Config validation requires
network access to the pinned remote include, while it does not pull service
images.
