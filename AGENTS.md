# AGENTS.md

Guidance for AI coding agents (Claude Code, Codex, Cursor) and humans working in this repository.

## Overview

Kotiki is a shared browser game where teams compete for space on a pixel-cat
canvas. The first release uses FastAPI, PostgreSQL, and an HTML canvas. Later
releases connect the game to Go services for metering and live updates.

## Commands

Everything runs in Docker. Nothing is installed on the host: no language runtimes, package managers or build tools.

- The user alone runs all local Make targets, linters, tests, and Docker
  operations, including builds and container lifecycle commands. Codex provides
  the exact commands and waits for the user's results when a local check is
  required.
- Use `make <target>` or `docker compose exec app <cmd>` for local project tooling.
- `make help` lists the available targets.
- Run all local checks inside the project's existing dev containers. Reuse the
  current checkout and Compose stack. Do not create duplicate checkouts,
  worktrees, containers, or verification stacks. Do not create temporary
  directories or write any files or directories outside the project workspace,
  including under `/tmp` or `$TMPDIR`. These requirements are mandatory. If a
  check cannot run within them, report the blocker and stop that check.

## Project structure

- `compose.yaml` defines the Docker Compose stack.
- `docs/architecture.md` describes the components and data flow.
- `docs/adr/` records project decisions.

## Conventions

- Everything committed to the repo is in English: code, comments, commit messages, docs.
- A new file follows the pattern of its neighbours: structure, naming scheme, headings. File names without spaces.
- DRY: knowledge lives in one place; similar-looking code is not duplication by itself.
- Simplest code that passes the tests; no abstraction, option or layer without a current use.
- An interface only where there are two implementations or a deliberate swap point recorded in an ADR.
- One module or class, one responsibility; depend on abstractions, not on concrete implementations.
- Follow `CONTRIBUTING.md`: commit messages, branches, PRs.
- Architecture decisions are recorded in `docs/adr/` (copy `docs/adr/template.md`).
- One ADR records one decision and has one status; related decisions are separate ADRs that reference each other.
- Record a changed decision in a new ADR that links to the original. Mark the original `Superseded by NNNN` only when it is fully superseded. If a legacy ADR bundles several decisions, leave it intact and state in the new ADR exactly which part it replaces.

## Communicating with the developer

- Call files, jobs and tools by their real names and paths: `.github/workflows/ci.yml`, the `compose` job, `make config` — never "the YAML", "the workflow file" or other improvised shorthand.
- Do not invent new names for existing things; use the names already present in the repo. When referring to a construct for the first time, name the file and line or section it lives in.

## Codex

- Never develop on `main`. Use it for read-only investigation and verification. Make code and documentation changes on a task branch based on `stage`.
- When the task branch changes are ready to commit, proactively tell the user that it is time to run the pre-commit checks. Give the exact commands for `make lint`, `make test`, and the checks for any affected configuration or workflows. Wait for the user to confirm that all checks passed on the working tree before committing it. Treat CI as a separate release requirement.
- The Codex hook in `.codex/hooks.json` prompts for those checks before a commit. Use `git -c kotiki.codexChecksConfirmed=true commit` only after the user confirms that all required checks passed on the current changes. Keep the hook's standard command list in `.codex/hooks/pre-commit.jq`.
- Merge the task branch into `stage` locally and push only after its changes have passed those local checks. If a rebase, merge, or subsequent edit changes the checked contents, get a fresh local pass before committing the changed contents, integrating them into `stage`, or pushing them.
- Open pull requests only from `stage` to `main`, with the same contents that passed local checks. Before handing a release PR to the user for approval, verify that all CI workflows and checks triggered for its current head commit have passed. If the PR head changes, verify CI again before handing it back. Leave the PR open for the user to merge.
- If applicable instructions conflict, identify the conflicting rules and ask the user which to follow before proceeding with the affected work.
- Use the project skills and checklists in `.agents/skills` and `.agents/references`.
- Keep private key files out of tool inputs and outputs. Do not perform recursive deletion of root or home, force pushes, hard resets, ignored-file cleanup with `git clean -x` or `-X`, or `docker compose down` with volume deletion.

### Model routing

| Role | Model | Reasoning effort | Use |
| --- | --- | --- | --- |
| [`code_designer`](.codex/agents/code-designer.toml) | GPT-6.2 Sol | Medium | Default for major project decisions and code-level design. |
| [`worker`](.codex/agents/worker.toml) | GPT-6 Luna | Low | Scoped implementation, file operations, searches, and targeted verification. |
| [`project_architect`](.codex/agents/project-architect.toml) | GPT-6.2 Astra | High | Architecture analysis only upon explicit request to use Astra. |

- Use Astra only for the work the user explicitly assigns to it. Route the remaining work as usual.
- For project decisions, get the analysis before proposing a direction to the user. For code design, ask for a concise implementation approach and verification plan.
- Give `worker` the approved approach and only the context needed to implement and verify it. If implementation reveals an unresolved design choice, return it to the appropriate design role.
- Use only the roles needed for the task. Handle trivial work directly when delegation would cost more than the work itself. Keep user communication in the main session.

## Delegation between agents

### Calling agent (Codex)

- Follow the user's project and global model configuration for both Codex and Claude Code. Use a configured role where it fits, and ask the user if a model choice is needed and no role fits. To start Claude Code directly in a configured role, pass `--agent <name>` and omit `--model`.
- Give Claude Code a scoped task and add `Caller: Codex` to the system prompt with `--append-system-prompt`. Use CLI permission and tool settings to enforce the agreed task scope.
- When following up, use `--resume <session_id>` and repeat the role selection, caller marker, and tool and permission flags from the original invocation.
- If delegation becomes recurring, agree on a separate settings profile and verify its effective permissions. Claude Code merges allow rules from active settings, so use explicit denials for inherited permissions that need to be blocked.

### Called agent (Claude Code)

- When the system prompt contains `Caller: Codex`, return a short summary, file references, and any questions for Codex.

## Testing

- Test first: write a failing test, then the code that makes it pass.
- The user runs local tests via `make test`.
- TBD: test layout and tooling once the stack is configured.

## Security

- Never read, print or edit secrets or runtime environment files, including `envs/secrets/`, `.env`, and `.env.*`. The committed `.env.example` template may be read and edited.
- TBD
