# 0017. Integrate features through stage

## Status

Accepted

## Date

2026-12-06

## Context

The first release has several dependent changes. CI must check each change
before later work builds on it. Main keeps the squash-only workflow from
[ADR 0013](0013-main-changes-land-through-squash-merged-prs.md).

## Decision

Create `stage` from `main`. Start each feature branch from the current `stage`
and open a pull request back to it. Squash-merge the feature after review and a
successful CI run. Open one release pull request from `stage` to `main`. The
repository owner decides when to merge it.

## Alternatives considered

- Base each feature on `main`. Dependent work would need to carry changes that
  are already integrated into `stage`.

## Consequences

Features can build on earlier reviewed changes. Start the next release from the
updated `main` after the release is squash-merged.
