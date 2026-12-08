# 0021. Keep stage as a long-lived integration branch

## Status

Accepted

## Date

2026-12-08

## Context

[ADR 0017](0017-integrate-features-through-stage.md) defines `stage` as the
integration branch for reviewed features. The repository setting
`delete_branch_on_merge` also applied to the release PR whose head was `stage`,
so merging the release PR deleted that branch. This conflicts with the intended
single, persistent `stage` branch.

Because release PRs are squash-merged, `main` and `stage` do not share the
squash commit in their histories. Updating the existing `stage` with each
released `main` preserves the integration branch and makes the latest `main` an
ancestor of future release PRs.

## Decision

Keep one long-lived `stage` branch. Do not recreate or delete it for each
release. Set `delete_branch_on_merge` to `false` in `scripts/github/setup.sh`
and in the repository settings. After a release PR is squash-merged, merge the
updated `main` into the existing `stage` and push `stage` before starting the
next feature.

This repository setting applies to every pull request head, not only `stage`.
Feature branches are therefore retained automatically and may be deleted
explicitly after their PRs are merged; `stage` must remain.

This ADR clarifies the lifecycle of the branch established by ADR 0017; the
feature-to-stage and release-PR workflow in ADR 0017 remains in effect.

## Alternatives considered

- Recreate `stage` from `main` after every release: rejected because it breaks
  the single-branch lifecycle and loses the existing integration branch
  history.
- Keep automatic head-branch deletion and protect only `stage`: rejected
  because the repository setting is broad and the persistent branch must not
  depend on automatic deletion behavior.

## Consequences

- The `stage` branch remains available across releases.
- A merge commit brings each squash-merged `main` release into `stage` before
  the next feature cycle.
- Merged feature branches are not deleted automatically and require explicit
  cleanup when desired.
