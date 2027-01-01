#!/usr/bin/env bash
# PreToolUse hook for Bash: before a git commit, checks that every changed JSON file parses.
# Exit 2 blocks the commit; stderr goes to the agent.
set -euo pipefail

command=$(jq -r '.tool_input.command // ""')
[[ "$command" =~ (^|[^[:alnum:]_-])git[[:space:]].*commit([[:space:]]|$) ]] || exit 0

cd "${CLAUDE_PROJECT_DIR}"
invalid=()
while IFS= read -r -d '' file; do
  [[ -f "$file" ]] || continue
  jq -e . "$file" >/dev/null 2>&1 || invalid+=("$file")
done < <(
  git diff -z --name-only HEAD -- '*.json' ':!envs/secrets/**'
  git ls-files -z --others --exclude-standard -- '*.json' ':!envs/secrets/**'
)

if ((${#invalid[@]})); then
  echo "Blocked by .claude/hooks/check-json.sh: invalid JSON in ${invalid[*]}" >&2
  exit 2
fi
exit 0
