# Project template

Starting point for a web application or web service demo. It is stack-neutral: it carries the repository foundations (agent configs, CI, Compose, environment configuration, ADRs) and leaves the language, framework and tooling to the first stack ADRs.

Target stacks: Go, Ruby, PHP, Python, Node.js/TypeScript. Also fits: Elixir, Rust.

## What is inside

```
AGENTS.md, CLAUDE.md          agent guidance (stack sections are TBD placeholders)
CONTRIBUTING.md               Conventional Commits, branches, PRs
README.md                     project readme (placeholders)
Makefile                      entry point for selecting a Compose environment
compose.yaml                  shared service definitions
.env.example                  template for environment variables
envs/README.md                environment setup
docs/adr/                     architecture decisions and template
.github/                      CI workflow, PR template, dependabot
scripts/github/               rulesets and setup.sh (protected main, required checks)
.claude/                      settings, guard hook, subagents, skills, references
.codex/, .agents/             Codex config; symlinks to the shared skills and references
CLAUDE.local.md               personal rules (git-ignored in a real project)
.local/                       status.md, todo.md (git-ignored in a real project)
.claude/settings.local.json   personal settings (git-ignored in a real project)
.claude/agents/docs-editor.md user-level subagent used by CLAUDE.local.md, kept for self-containment
```

## Start a project

1. Copy the directory: `cp -R <template> <new-project> && cd <new-project>`.
2. Replace the placeholder: `grep -rl __PROJECT__ . | xargs sed -i '' 's/__PROJECT__/myproject/g'` (macOS `sed`; on Linux use `sed -i`).
3. Copy `.env.example` to `.env.dev` and fill in development values as needed.
4. `git init -b main`.
5. When the GitHub repository exists, run `scripts/github/setup.sh` (rulesets for `main` and tags).

## Fill in first

- `AGENTS.md`: Overview, Commands, Project structure, Testing and the Security TBD.
- `README.md` and `docs/architecture.md` placeholders.
- `CLAUDE.md`: the model table stays as is.
- First stack ADRs: language and runtime, framework, and the tools for the quality gates of ADR 0012.
- Then wire the stack: compose services, `make test` / `lint` / `fmt` / `hooks`, the commented `lint` and `test` jobs in `.github/workflows/ci.yml`, ecosystem entries in `.github/dependabot.yml`.

## Per-stack first steps

The first stack ADR decides the language/runtime version, the framework, and for the quality gates of ADR 0012 the formatter, linter, static analysis, security scan, test runner and dependency manager. Typical options:

- Go: modules; gofmt, golangci-lint (staticcheck), `go test`, govulncheck.
- Ruby: Bundler; RuboCop, Brakeman, bundler-audit, Minitest or RSpec.
- PHP: Composer; Pint or PHP-CS-Fixer, PHPStan or Psalm, PHPUnit or Pest, `composer audit`.
- Python: uv or pip-tools/Poetry; Ruff, mypy or pyright, pytest, pip-audit.
- Node.js/TypeScript: npm, pnpm or yarn; Prettier, ESLint, `tsc`, Vitest or Jest, `npm audit`.
- Elixir, Rust (also fit): Mix with `mix format`, Credo, Dialyzer, ExUnit; Cargo with rustfmt, Clippy, `cargo test`, cargo-audit.

## Template ADRs

| ADR | Decision |
|---|---|
| 0001 | Architecture decisions are recorded as ADRs |
| 0002 | Test runs without secrets |
| 0004 | Agents do not read secrets |
| 0005 | Claude Code enforces the secrets rules (deny rules, guard hook) |
| 0006 | One ADR records one decision |
| 0007 | Four environments; CI runs `ENV=test` |
| 0008 | All environment variables are required (`${VAR:?}`) |
| 0009 | Configuration through environment variables, not framework secret stores |
| 0010 | Everything runs in Docker; `make` is the entry point |
| 0011 | One compose project until the first real deployment |
| 0012 | Development containers run as the host user |
| 0013 | Code quality gates block a commit and a merge |
| 0014 | Main changes land through squash-merged PRs |
| 0015 | All environments use one Compose definition |
| 0016 | Environment values stay outside version control |

## Conventions the template encodes

- One ADR records one decision and has one status; a changed decision gets a new ADR.
- Environment setup and precedence are documented in `envs/README.md`.
- Commits follow Conventional Commits; branches are `<type>/<task-id>-<short-description>`; PRs are squash-merged and the PR title is the commit message.
- Quality gates (formatter, linter, static analysis, security scan, dependency audit, coverage threshold, pre-commit hook) are added per stack, behind `make lint`, `make test`, `make hooks`.
- Test first: a failing test, then the code.
