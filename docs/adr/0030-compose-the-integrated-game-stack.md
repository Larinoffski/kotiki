# 0030. Compose the integrated game stack

## Status

Accepted

## Date

2026-12-20

## Context

The standalone game can start with PostgreSQL. Integration and load runs need
Gohl and the broadcast hub together. The observability profile already starts
both services. Using it as the combined entry point also requires Grafana
configuration and starts the monitoring services.

## Decision

Compose the integrated stack from the base definition and the Gohl and hub
overlays. The Gohl overlay retains the published, versioned Compose include
from [ADR 0022](0022-opt-in-gohl-compose-include.md). The hub overlay includes
a local fragment for the digest-pinned hub container, without a sibling
checkout. Both overlays supply their connection settings through the parent
`app` definition so Compose can merge them before loading the included services.

Expose the combined stack through `make up-stack`. Build `make up-observability`
on the same stack and add the profile from
[ADR 0028](0028-use-an-opt-in-observability-profile.md). Keep targeted startup
paths for the standalone game or one integration so those runs need only their
own configuration.

## Alternatives considered

- Start both integrations by default. This would require external service
  images and credentials for every development run.
- Use the monitoring command for every integrated run. This would add
  Prometheus and Grafana even when only the game integrations are needed.
- Copy the full service definitions into a second combined Compose file. This
  would give the combined and individual targets independent configuration
  that could drift as service versions and settings change.

## Consequences

All services share the Kotiki Compose project and its existing network and
volumes. The combined stack can start with the two integration configurations.
The monitoring profile additionally requires the Grafana settings. Both paths
can be validated without pulling service images.
