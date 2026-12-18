# Shared pin resolution for hooks — source this, then call thalamus_resolve_scope
# (or thalamus_repo_root for the checkout the harness itself lives in).
#
# Precedence, highest first: the subagent that issued this tool call, then the
# agent picker, then the environment. Each channel exists because the one below
# it lies in a case the one above it sees.
#
# The agent picker (`claude --agent thalamus-<scope>`) starts a pinned persona
# without threading THALAMUS_SCOPE, so the env alone lies about the pin (measured
# 2026-07-18: all three pinned expert sessions carried
# CLAUDE_CODE_AGENT=thalamus-<scope> with THALAMUS_SCOPE=main).
#
# A subagent inherits its launcher's environment wholesale, so both CLAUDE_CODE_AGENT
# and THALAMUS_SCOPE describe who *spawned* it and never who is running. Only the
# tool-hook payload's `agent_type` names the running agent, and it is authoritative
# where it is present. Measured 2026-08-11 over ~/.thalamus/traces: across 1132 tool
# calls issued by thalamus-* subagents in 52 sessions, env-only resolution named the
# right scope 6.4% of the time — `main` 75.9%, and a *different* expert's scope 17.8%,
# which applies the wrong boundary rather than none.
#
# This is where the hook and harness/pin.resolve_pin legitimately diverge, and the
# divergence is the point rather than drift to be repaired: the payload channel exists
# only per tool call, so the MCP server — which reads its env once at process start —
# cannot see it. The hook is the more accurate of the two. Precedence and manifest
# check stay in step; the extra channel does not.

# The Thalamus checkout this script sits in, or nothing for an installed wheel — the
# bash mirror of contract/paths.CHECKOUT, from the same test: the package directory
# (three up from hooks/claude-code/) sits under a `src/` whose parent holds
# `pyproject.toml`. Anchored on BASH_SOURCE and NOT on CLAUDE_PROJECT_DIR, which names
# the session's *working* project and is a different repo entirely whenever a session
# runs outside the checkout (`thalamus spawn --dir`).
thalamus_checkout() {
  local pkg src
  pkg="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)" || return 0
  src="$(dirname "$pkg")"
  if [ "${src##*/}" = "src" ] && [ -f "$(dirname "$src")/pyproject.toml" ]; then
    dirname "$src"
  fi
}

# The tier-0 config directory — the bash mirror of contract/manifest.config_root:
# THALAMUS_CONFIG_DIR, then the checkout's `config/`, then ~/.thalamus/config.
thalamus_config_root() {
  local checkout config
  checkout="$(thalamus_checkout)"
  if [ -n "${THALAMUS_CONFIG_DIR:-}" ]; then config="$THALAMUS_CONFIG_DIR"
  elif [ -n "$checkout" ]; then config="$checkout/config"
  else config="$HOME/.thalamus/config"
  fi
  printf '%s' "${config/#\~/$HOME}"
}

# The command that runs this install's `thalamus` CLI, into the array THALAMUS_CLI —
# the bash mirror of contract/paths.cli_argv. A checkout runs `uv run --project
# <checkout> thalamus`; an installed wheel runs the interpreter `thalamus init`
# recorded in ~/.thalamus/python, as `<python> -m thalamus`. Returns non-zero, with
# the reason in hook-failures.log, when neither can run.
#
# `--project` rather than the session's cwd: a session pinned into another repo has a
# cwd that is not a uv project with thalamus in it, so a cwd-anchored invocation
# resolves no `thalamus` command. `--project` (not `--directory`) leaves the child's
# cwd alone.
thalamus_cli_argv() {
  local checkout py
  checkout="$(thalamus_checkout)"
  if [ -n "$checkout" ]; then
    thalamus_require_binaries uv || return 1
    THALAMUS_CLI=(uv run --project "$checkout" thalamus)
    return 0
  fi
  py="$(cat "$HOME/.thalamus/python" 2>/dev/null)"
  if [ -z "$py" ] || [ ! -x "$py" ]; then
    thalamus_record_failure "no interpreter recorded in ~/.thalamus/python (found: '${py}') — run \`thalamus init\`"
    return 1
  fi
  THALAMUS_CLI=("$py" -m thalamus)
}

# The binaries thalamus_cli_argv needs on PATH: `uv` for a checkout, none for an
# installed wheel. For a hook's own `thalamus_require_binaries jq $(thalamus_cli_needs)`,
# so one record names everything that is missing at once.
thalamus_cli_needs() {
  if [ -n "$(thalamus_checkout)" ]; then printf 'uv'; fi
}

# THALAMUS_CLI as one string of single-quoted words, for a script handed to `sh -c`.
# Call thalamus_cli_argv first.
thalamus_cli_quoted() {
  local word out=""
  for word in "${THALAMUS_CLI[@]}"; do
    out="$out'${word//\'/\'\\\'\'}' "
  done
  printf '%s' "${out% }"
}

# An interpreter with this package importable, for a hook that runs Python directly:
# the checkout's own .venv interpreter, else the one `thalamus init` recorded. Prints
# nothing when there is neither; the caller decides what that costs it.
thalamus_python() {
  local checkout py
  checkout="$(thalamus_checkout)"
  if [ -n "$checkout" ]; then
    py="$checkout/.venv/bin/python"
  else
    py="$(cat "$HOME/.thalamus/python" 2>/dev/null)"
  fi
  if [ -n "$py" ] && [ -x "$py" ]; then printf '%s' "$py"; fi
}

# Sandbox guard — call at the top of every hook, right after sourcing this file.
#
# Thalamus runs headless `claude -p` / `agent -p` subprocesses to distill sessions
# and to ingest documents (harness/agents.py). Each is a full session to its own
# harness: transcript on disk, SessionEnd fired, the user-scope hook suite armed. On
# Claude Code a `-p` run without `--bare` loads `~/.claude` and runs the hooks there
# (A0220, cites-as-live). Unguarded, the hooks that make memory fire inside the machinery that makes
# memory — the sandbox distills itself, its summary paraphrases the session it was
# distilling, and its own headless run distills one level deeper.
#
# THALAMUS_SANDBOX is set by the parent (agents.sandbox_env) and inherited by the
# CLI, hence by these hooks. A sandbox is not a session: no hook fires in one.
thalamus_sandbox_guard() {
  if [ -n "${THALAMUS_SANDBOX:-}" ]; then
    exit 0
  fi
}

# The binaries this hook cannot run without. Returns 1 when one is gone, after
# leaving a record of which and when in ~/.thalamus/logs/hook-failures.log.
#
# `thalamus init` verifies jq and uv once and nothing checks again. Every hook parses
# its stdin with jq under `set -euo pipefail`, and SessionEnd shells out through uv,
# so a binary removed, moved off PATH or shadowed after install kills the hook on its
# first command — non-zero, with no output on any surface the operator reads.
# Distillation then stops and memory quietly stops accumulating, which is exactly the
# latent failure the installer exists to prevent, left open one step downstream.
#
# The record is the whole point: `thalamus init --check` can say jq is missing *now*,
# but only this can say that eleven sessions ended while it was. `command -v` is a
# shell builtin, so a healthy hook pays one builtin per binary and spawns nothing;
# everything below is on the failure path.
#
# $@: binary names. Call it before the first use of any of them.
thalamus_require_binaries() {
  local bin missing=""
  for bin in "$@"; do
    command -v "$bin" >/dev/null 2>&1 || missing="$missing $bin"
  done
  [ -n "$missing" ] || return 0
  thalamus_record_failure "not on PATH:$missing — this session was not distilled. Restore it, then re-run \`thalamus init --check\`"
  return 1
}

# One line in hook-failures.log, naming the hook that could not run and why. Returns
# 0 whether or not the line could be written: the record is best-effort, and the
# caller has already decided to stop.
thalamus_record_failure() {
  local log_dir="$HOME/.thalamus/logs"
  mkdir -p "$log_dir" 2>/dev/null || return 0

  # bash's own clock where it has one (4.2+), `date` where it does not. The whole
  # point of the record is *when*, so it is worth one process on a path that only
  # runs when something is already broken.
  local now=""
  printf -v now '%(%Y-%m-%dT%H:%M:%SZ)T' -1 2>/dev/null \
    || now="$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null)"
  # The outermost script on the stack is the hook the harness ran; the helpers that
  # call this sit above it. `##*/` rather than basename: naming the failure must not
  # depend on another binary being present.
  local hook="${BASH_SOURCE[${#BASH_SOURCE[@]}-1]##*/}"
  printf '%s %s: %s\n' "$now" "$hook" "$1" >>"$log_dir/hook-failures.log" 2>/dev/null || true
}

# The stdin read for a PreToolUse guard, and the only one any of them may use.
#
# Every guard parses its payload with jq under `set -euo pipefail`. Four inputs abort
# the script before a single line of guard logic runs — jq missing (127), jq refusing
# malformed JSON (5), an empty or whitespace-only payload (which every guard's
# `// empty` fallback turns into a plain `exit 0`), and valid JSON that is not one
# object (`null` falls through the same fallback to 0; `[]`, `"x"` or `1` make jq die
# with 5 on the first `.field`) — and not one of those codes is the blocking code. From
# outside, a guard that examined the call and approved it and a guard that died before
# looking are the same event, so an unreadable payload is a way past every boundary the
# manifests draw.
#
# Reading through this makes all four a block instead. It sets `thalamus_guard_input`
# for the caller, and on any of the three it prints the reason and exits 2 — the code
# Claude Code reads as "deny, and show stderr to the model". Call it as a bare
# statement, never in a command substitution: the `exit` has to end the guard, not a
# subshell.
#
# $1 (optional): the guard's name, for the message the model is shown.
thalamus_guard_input=""
thalamus_read_guard_input() {
  local name="${1:-this guard}" reason="" rc=0
  thalamus_guard_input=$(cat)

  if [ -z "$thalamus_guard_input" ]; then
    reason="the hook payload was empty"
  else
    # One jq invocation answers all three questions, which `command -v` cannot: a jq
    # that is present and broken — shadowed by a stub, or a wrapper script that is not
    # jq — passes a `command -v` test and then fails identically to a missing one. 127
    # is the shell's own "no such command" and is not in jq's exit set (0/1/2/3/5), so
    # it separates the two without a second probe. `-s` gathers the whole stream into
    # one array, so whitespace (an empty stream) and two concatenated objects are
    # counted rather than slipping past; `-e` turns a false answer into 1, which a parse
    # error (2 or 5, by jq release) never is.
    printf '%s' "$thalamus_guard_input" \
      | jq -e -s 'length == 1 and (.[0] | type) == "object"' >/dev/null 2>&1 || rc=$?
    if [ "$rc" = 127 ]; then
      reason="jq is not on PATH"
    elif [ "$rc" = 1 ]; then
      reason="the hook payload is not a single JSON object"
    elif [ "$rc" != 0 ]; then
      reason="the hook payload is not valid JSON"
    fi
  fi
  [ -n "$reason" ] || return 0
  thalamus_refuse_unreadable "$name" "$reason"
}

# The refusal itself, so every "could not read the call" path words it identically.
#
# $1: the guard's name. $2: the reason, as a noun phrase.
thalamus_refuse_unreadable() {
  printf 'Blocked by %s: %s, so the guard could not read the tool call it exists to examine. A guard that cannot parse its input denies rather than permits — otherwise an unreadable payload passes every boundary. Run `thalamus init --check` and report this to the operator; nothing inside this session can repair it.\n' \
    "$1" "$2" >&2
  exit 2
}

# The command a Bash-matched guard was given, or a refusal.
#
# On a hook whose matcher is `Bash`, `tool_input.command` is what the event *is* —
# Claude Code does not raise one without it. So an empty read here is not a call with
# nothing to inspect, it is a payload this guard cannot read, and the same rule
# applies as to malformed JSON: deny rather than wave it through. Treating it as
# "nothing to check" is a way past the boundary for any payload whose shape drifts.
#
# Only for `Bash` matchers. `role-guard.sh` matches Edit/Write/Skill and `room-guard.sh`
# matches SendMessage, where a call legitimately carries no command and an absent one
# means the guard has nothing to say — not that it was blinded.
#
# $1 (optional): the guard's name, for the message the model is shown.
thalamus_guard_command=""
thalamus_read_guard_command() {
  local name="${1:-this guard}"
  thalamus_guard_command=$(printf '%s' "$thalamus_guard_input" \
    | jq -r '.tool_input.command // empty' 2>/dev/null || true)
  [ -n "$thalamus_guard_command" ] && return 0
  thalamus_refuse_unreadable "$name" "the payload carries no tool_input.command to examine"
}

# The room this session belongs to — the collaboration it witnessed, empty when it
# worked alone. Mirror of harness/pin.resolve_room. Env-only and deliberately without
# the agent-picker fallback the pin has: a room is one launch decision covering a set
# of processes, so there is no second channel to disagree with. Empty is the honest
# default — inferring a room from co-timing would manufacture the very correlation
# the field exists to make detectable.
thalamus_resolve_room() {
  printf '%s' "${THALAMUS_ROOM:-}"
}

# The session this one was forked from (`claude --resume <id> --fork-session`), empty
# when it started cold. Mirror of harness/pin.resolve_forked_from. The launcher must
# supply it: the harness mints the fork a new session id and tells it nothing about the
# old one, and recovering the link from transcript content afterwards would be inference
# over model-written text. Where room says "we saw the same thing", this says "I came
# from you" — so a fork's agreement with its parent corroborates nothing.
thalamus_resolve_forked_from() {
  printf '%s' "${THALAMUS_FORKED_FROM:-}"
}

# Whether the operator is in the loop: `attended` or `autonomous`, written into the
# pin ledger and read back by harness/pin.ledger_session_type. A launcher's declaration
# (THALAMUS_SESSION_TYPE) wins; a headless run nobody declared is autonomous, because
# reading an unattended run as attended would put its conclusions at first-party trust
# and its threads in the operator's queue. CLAUDE_CODE_ENTRYPOINT is `sdk-cli` under
# `claude -p` and `cli` in a terminal; anything else, including unset, reads attended.
# (A0246, cites-as-live)
#
# Builtins only, and bash 3.2's (macOS): preflight.sh decides from this whether a hook
# that cannot run fails closed, so it must still answer on a PATH with no coreutils.
thalamus_resolve_session_type() {
  local declared="${THALAMUS_SESSION_TYPE:-}" nocase
  declared="${declared//[[:space:]]/}"
  nocase="$(shopt -p nocasematch)"
  shopt -s nocasematch
  case "$declared" in
    attended) eval "$nocase"; printf 'attended'; return 0 ;;
    autonomous) eval "$nocase"; printf 'autonomous'; return 0 ;;
  esac
  eval "$nocase"
  case "${CLAUDE_CODE_ENTRYPOINT:-}" in
    sdk*) printf 'autonomous' ;;
    *) printf 'attended' ;;
  esac
}

# $1 (optional): the tool-hook payload's `agent_type`. Pass it from every hook that
# receives a tool payload; omit it in session-lifecycle hooks, which have none.
#
# Ordering, not short-circuiting. A non-Thalamus subagent (`general-purpose`,
# `Explore`) names an agent_type that matches no manifest, and it must fall through
# to the launcher's pin — otherwise "spawn a general-purpose subagent to write the
# fix" is a one-line route around every expert's boundary.
thalamus_resolve_scope() {
  local config scope candidate
  config="$(thalamus_config_root)"
  # agent_type first: inside a subagent the whole environment is still the session's,
  # CLAUDE_CODE_AGENT included, and only the payload names the subagent.
  # (A0201, cites-as-live)
  for candidate in "${1:-}" "${CLAUDE_CODE_AGENT:-}"; do
    [ -n "$candidate" ] || continue
    [ "${candidate#thalamus-}" != "$candidate" ] || continue
    scope="${candidate#thalamus-}"
    if [ -f "$config/experts/$scope.yaml" ]; then
      printf '%s' "$scope"
      return
    fi
  done
  printf '%s' "${THALAMUS_SCOPE:-main}"
}

# Every expert scope with a manifest on disk, space-separated, sorted. The bash
# mirror of contract/manifest.available_scopes, and read on each call for the same
# reason: the expert set grows, and a surface that names a fixed subset of it goes stale
# the day an expert is added — silently, since a list of experts looks equally
# plausible whether or not it is complete. $1 (optional) excludes one scope.
thalamus_experts() {
  local config exclude="${1:-}" path scope out=""
  config="$(thalamus_config_root)"
  for path in "$config"/experts/*.yaml; do
    [ -f "$path" ] || continue          # no glob match: the literal pattern
    scope="$(basename "$path" .yaml)"
    [ "$scope" != "$exclude" ] || continue
    out="$out $scope"
  done
  printf '%s' "${out# }"
}

# What every tool hook actually wants: resolve against the payload it already read.
# $1 is the raw payload. Session-lifecycle hooks have no payload field to pass and
# call thalamus_resolve_scope directly.
thalamus_scope_from_payload() {
  thalamus_resolve_scope "$(printf '%s' "${1:-}" | jq -r '.agent_type // empty' 2>/dev/null)"
}

# The agent definition a session with this pin would actually load, or empty.
#
# Precedence mirrors Claude Code's: the definition closest to the working directory
# wins, so the project's `.claude/agents/` outranks the user scope. CLAUDE_CONFIG_DIR
# is honoured for the user half because a room member's config dir is somewhere else
# entirely (harness/pin.ROOMS_DIR), and its `agents` is a symlink to the operator's.
thalamus_agent_file() {
  local scope="$1" candidate
  for candidate in "${CLAUDE_PROJECT_DIR:-}/.claude/agents/thalamus-$scope.md" \
                   "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/agents/thalamus-$scope.md"; do
    case "$candidate" in /.claude/*) continue ;; esac
    if [ -f "$candidate" ]; then
      printf '%s' "$candidate"
      return
    fi
  done
}

# Warn when this scope declares MCP servers that this process cannot have. Prints the
# warning, or nothing at all. Always succeeds — a detector that aborts its own hook
# reports less than no detector.
#
# The condition is worth detecting because it is otherwise invisible from inside. A
# scope whose tooling is its reason for existing (`designer` works through the Penpot
# server) gets a system prompt asserting that it is a visual designer working in a
# design tool; if the process has no design tool, nothing in the session says so and
# the model has no way to find out. Measured: a designer session ran this way for a
# whole task. Same shape as the Cursor workspace-trust gate — a launch condition the
# shared argv knew about and the hand path had nowhere to declare.
#
# Arming rides the agent definition (harness/pin._mcp_frontmatter), which is what
# makes the check possible at all: both failure modes reduce to a file on disk, so
# this needs neither a probe of the MCP surface (a hook cannot see it) nor a network
# call. Either the process did not pick this scope's agent, or the generated agent is
# stale and predates the scope's tooling.
thalamus_mcp_arming_warning() {
  local scope="${1:-main}" config mcp_file agent_file frontmatter name missing=""
  config="$(thalamus_config_root)"
  mcp_file="$config/mcp/$scope.json"
  [ -f "$mcp_file" ] || return 0

  local servers
  servers=$(jq -r '(.mcpServers // {}) | keys[]' "$mcp_file" 2>/dev/null) || return 0
  [ -n "$servers" ] || return 0

  if [ "${CLAUDE_CODE_AGENT:-}" != "thalamus-$scope" ]; then
    printf 'MIS-ARMED SESSION — READ THIS FIRST. The `%s` scope arms its own MCP servers (%s), declared in `config/mcp/%s.json` and carried on the `thalamus-%s` agent definition. This process was not launched with `--agent thalamus-%s`, so it does NOT have them. Do not attempt work that depends on those tools and do not improvise a substitute: report this to the operator and stop. The fix is to relaunch as `claude --agent thalamus-%s` (or `thalamus pin %s`); MCP servers arm per process, so nothing can repair it from inside this one.' \
      "$scope" "$(printf '%s' "$servers" | tr '\n' ' ' | sed 's/ $//')" "$scope" "$scope" "$scope" "$scope" "$scope"
    return 0
  fi

  agent_file="$(thalamus_agent_file "$scope")"
  if [ -z "$agent_file" ]; then
    printf 'MIS-ARMED SESSION — READ THIS FIRST. This session is pinned to `%s`, whose MCP servers (%s) are declared on its agent definition — and no `thalamus-%s.md` is on disk in either the project or user agents directory. Report this to the operator and stop; `thalamus pin %s` regenerates it, but only a new process can arm the servers.' \
      "$scope" "$(printf '%s' "$servers" | tr '\n' ' ' | sed 's/ $//')" "$scope" "$scope"
    return 0
  fi

  # Frontmatter only: the body names the servers in prose (the self-check paragraph
  # render_agent writes), so scanning the whole file would find the names in the very
  # text that exists to describe their absence and report every stale file as healthy.
  frontmatter=$(awk 'NR==1 && $0=="---"{inside=1; next} inside && $0=="---"{exit} inside' "$agent_file")
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    grep -qE "^[[:space:]]*-[[:space:]]*${name}:" <<< "$frontmatter" || missing="$missing $name"
  done <<< "$servers"

  [ -n "$missing" ] || return 0
  printf 'MIS-ARMED SESSION — READ THIS FIRST. `config/mcp/%s.json` declares MCP servers (%s) that `%s` does not carry in its frontmatter, so this process never armed them. The generated agent file is stale. Report this to the operator and stop rather than working around the missing tools; `thalamus pin %s` regenerates the file, and the servers arm only in a new process.' \
    "$scope" "${missing# }" "$agent_file" "$scope"
}

# The skills this scope holds alone, as one paragraph for the SessionStart context, or
# nothing when it holds none. Always succeeds, for the same reason as the check above.
#
# A scope skill lives at `config/skills/<scope>/<name>/SKILL.md`, beside
# `config/mcp/<scope>.json`, and deliberately not under a skills directory the harness
# scans: everything there is listed to every session, which is the property a scope
# skill exists not to have. The harness therefore never loads it, and this paragraph is
# the whole of its discovery — name, description and path, the first stage of the
# Agent Skills format, with the body read on demand from the path.
thalamus_scope_skills() {
  local scope="${1:-main}" dir skill_md name description listing=""
  dir="$(thalamus_config_root)/skills/$scope"
  [ -d "$dir" ] || return 0
  for skill_md in "$dir"/*/SKILL.md; do
    [ -f "$skill_md" ] || continue          # no glob match: the literal pattern
    name=$(thalamus_frontmatter_field "$skill_md" name)
    description=$(thalamus_frontmatter_field "$skill_md" description)
    [ -n "$name" ] || name="$(basename "$(dirname "$skill_md")")"
    listing="$listing \`${name}\` (${skill_md}): ${description:-no description given}"
  done
  [ -n "$listing" ] || return 0
  printf 'Skills held by scope `%s` alone. They are not in the Skill tool'"'"'s list and cannot be invoked through it: when a task matches one, Read its SKILL.md at the path given before starting and follow it; any file it names sits beside it.%s' \
    "$scope" "$listing"
}

# One single-line field from a Markdown file's YAML frontmatter, or nothing.
thalamus_frontmatter_field() {
  awk -v key="$2" 'NR==1 && $0=="---"{inside=1; next} inside && $0=="---"{exit}
    inside && index($0, key ":")==1 {sub("^" key ":[[:space:]]*", ""); print; exit}' "$1"
}
