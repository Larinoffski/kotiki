def required_checks:
  [
    "make lint",
    "make test"
  ];

def git_command:
  "(^|[;&|\\n])[[:blank:]]*(?:command[[:blank:]]+)?(?:[^[:space:];&|]+/)?git[[:blank:]]+";

def git_options:
  "(?:(?:-C|-c)[[:blank:]]+(?:\"[^\"]*\"|'[^']*'|[^[:space:];&|]+)[[:blank:]]+|--no-pager[[:blank:]]+)*";

def commit_subcommand:
  "commit(?=[[:space:];&|]|$)";

def confirmed_commit:
  "-c[[:blank:]]+kotiki\\.codexChecksConfirmed=true[[:blank:]]+" + commit_subcommand;

(.tool_input.command // "")
| select(test(git_command + "(?!" + confirmed_commit + ")" + git_options + commit_subcommand))
| {
    systemMessage: ("Before Codex commits, run these checks in your terminal and confirm they passed:\n" + (required_checks | join("\n"))),
    hookSpecificOutput: {
      hookEventName: "PreToolUse",
      permissionDecision: "deny",
      permissionDecisionReason: ("Ask the user in chat to run:\n" + (required_checks | join("\n")) + "\nWait for confirmation on the current changes before using git -c kotiki.codexChecksConfirmed=true commit.")
    }
  }
