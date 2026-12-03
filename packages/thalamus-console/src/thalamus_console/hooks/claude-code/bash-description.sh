#!/bin/bash
# Thalamus PreToolUse hook — refuse a Bash call that carries no `description` (Claude Code).
#
# The console's read view shows a Bash call's row as its tool's name and the call's own
# `description`, the moment the call is served. A call without one waits for a phrase
# written by Haiku (phrase.py), which the operator sees as a bare "bash:" for seconds to
# tens of seconds. Bash's `description` is optional, and whole sessions leave it out,
# so this hook refuses the call and says why; the model runs it again with one.
#
# Exit 2 blocks a PreToolUse call and hands the hook's stderr to the model as the
# call's error (A0301, cites-as-live).
#
# Only a call the read view phrases is refused: one a subagent made carries `agent_id`
# in its payload and is let through, since the read view does not phrase a subagent's
# calls. Wired on `Bash|Monitor` rather than `Bash`, because a `Bash` matcher also runs
# on Monitor's commands, handed over as a Bash call; a matcher naming Monitor gets the
# Monitor call as itself, and this script lets every tool but Bash through.
#
# Cursor reads `~/.claude/settings.json` and runs its PreToolUse hooks under its own
# event name, matchers included (contract/boundaries.py). Its shell tool has no
# `description` to give, so a payload carrying Cursor's `cursor_version` or
# `conversation_id` is let through.
#
# A hook that cannot read its payload lets the call through: a missing description
# costs the operator a few seconds of an empty row, never a refused command.
#
# Wired by `thalamus init` from `thalamus_console.plugin.register_hooks`.

set -uo pipefail

# Read with `cat`, never by reopening `/dev/stdin`: the hook's stdin is a socket
# (A0204, cites-as-live).
input=$(cat)

command -v jq >/dev/null 2>&1 || exit 0
verdict=$(jq -r '
  if .tool_name != "Bash" then "pass"
  elif (.agent_id // "") != "" then "pass"
  elif has("cursor_version") or has("conversation_id") then "pass"
  elif ((.tool_input.description // "") | tostring | test("\\S")) then "pass"
  else "refuse" end' <<<"$input" 2>/dev/null) || exit 0

[ "$verdict" = refuse ] || exit 0

cat >&2 <<'EOF'
This Bash call has no `description`, so it was not run. Run the same command again with a `description`: 5-10 plain words saying what the command does, for a reader who does not read code. The operator follows the session in a console that shows that text as the call's row. Give every Bash call a description.
EOF
exit 2
