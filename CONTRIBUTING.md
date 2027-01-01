# Contributing

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <subject>

<body>

<footer>
```

- **type**:
  - `feat` — new functionality
  - `fix` — bug fix
  - `docs` — documentation
  - `test` — tests
  - `refactor` — restructuring without behavior change
  - `perf` — performance
  - `build` — build system, Docker
  - `ci` — CI pipeline
  - `chore` — maintenance: configs, dependencies
- **scope** — optional, the affected area: `feat(search):`, `build(docker):`.
- **subject** — English, starts with a lowercase letter, imperative mood ("add", not "added"), no trailing period, up to 72 characters.
- **body** — optional; explains why, not what the diff already shows.
- **footer** — optional, git trailers: `Refs: PROJ-123` links a task, `Closes #42` / `Fixes #42` closes the issue on merge to the default branch.
- **Breaking change** — `!` after the type (`feat(api)!: …`) or a `BREAKING CHANGE: …` footer.

Example:

```
fix(auth): handle expired refresh token

Refresh failed silently and logged the user out.

Refs: PROJ-123
```

## Branches

`main` is protected: no direct pushes, every change lands through a PR from `stage`.

Work happens on task branches cut from `stage` and merged back into `stage` locally. A task branch is named `<type>/<task-id>-<short-description>`, lowercase except the task id, words separated by hyphens:

```
feat/PROJ-123-cursor-pagination
fix/42-expired-refresh-token
```

`type` is one of the commit types above. Without a task, omit the id: `chore/update-editorconfig`.

## Pull requests

- PRs go only from `stage` to `main`.
- PRs are squash-merged; the PR title becomes the commit message, so it follows the commit message format.
- Task links (`Closes #42`, `Refs: PROJ-123`) go into the PR description.
- The PR description follows `.github/pull_request_template.md` (GitHub fills it in automatically).

## Git flow

1. `main` is protected and used only for reading and verification; changes reach it only through a PR from `stage`.
2. Before the first edit, cut a task branch from `stage` (`<type>/<task-id>-<short-description>`) and make every change there.
3. Before committing, run `make lint` and `make test` locally.
4. Commit the whole working tree to the task branch with a Conventional Commits message.
5. Merge the task branch into `stage` locally.
6. Merge `origin/main` into `stage`. If a rebase, merge or later edit changes the checked contents, run the local checks again before committing, merging into `stage` or pushing.
7. Push `stage`.
8. Open a PR from `stage` to `main` using `.github/pull_request_template.md`; its title becomes the squash commit message.
9. Wait for every CI check on the PR head to pass before handing the PR over for approval; check CI again whenever the head changes.
10. Only the maintainer merges the PR.
