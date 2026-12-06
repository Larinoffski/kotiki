# 0004. Claude Code enforces the secrets rules

## Status

Accepted

## Date

2026-11-27

## Context

ADR 0003 keeps secrets away from AI agents, and a rule that depends on judging each file is hard to enforce.

## Decision

Claude Code enforces ADR 0003: `.claude/settings.json` denies reading `envs/secrets/**` and `.env*`; the PreToolUse hook `.claude/hooks/guard.sh` blocks only secret paths in shell commands, file reads and searches. Other agents rely on the rules in `AGENTS.md`.

## Alternatives considered

- None recorded.

## Consequences

Enforcement is pattern-based: the hook checks command text, and Codex and Cursor follow the rule only as written.
