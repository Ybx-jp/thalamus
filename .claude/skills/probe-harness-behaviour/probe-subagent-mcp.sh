#!/usr/bin/env bash
# Probe (Claude Code): when a subagent's frontmatter declares an inline MCP server,
# does the subagent get its own server process, which one serves a same-named tool,
# what env does that process see, does any request carry the calling agent's identity,
# and what does SubagentStop carry. User settings and user MCP servers are excluded.
set -u
here=$(cd "$(dirname "$0")" && pwd)
srv="$here/mcp-servers/whoami-server.py"
out=$(mktemp -d "${TMPDIR:-/tmp}/subagent-mcp-probe.XXXXXX")
work="$out/work"; mkdir -p "$work"
log="$out/server.jsonl"
claude --version > "$out/claude-version.txt" 2>&1

def() {  # $1 = tag
  jq -nc --arg s "$srv" --arg l "$log" --arg t "$1" \
    '{type:"stdio", command:"python3", args:[$s], env:{PROBE_LOG:$l, PROBE_TAG:$t, THALAMUS_SCOPE:$t}}'
}
jq -n --argjson p "$(def parent)" '{mcpServers:{probe:$p}}' > "$out/mcp.json"

hook="$out/hook.sh"
cat > "$hook" <<H
#!/usr/bin/env bash
p=\$(cat); e=\$(printf '%s' "\$p" | jq -r .hook_event_name)
printf '%s\n' "\$(printf '%s' "\$p" | jq -c --arg agent "\${CLAUDE_CODE_AGENT:-}" '. + {hook_env_agent:\$agent}')" >> "$out/hooks.jsonl"
H
chmod +x "$hook"
jq -n --arg c "$hook" '{hooks:{
  SubagentStart:[{hooks:[{type:"command",command:$c}]}],
  SubagentStop:[{hooks:[{type:"command",command:$c}]}],
  PreToolUse:[{matcher:"mcp__probe.*",hooks:[{type:"command",command:$c}]}]}}' > "$out/settings.json"

say='List every tool name you have that starts with mcp__probe, then call each of them once, then reply with the list and each call result verbatim.'
agents=$(jq -nc --arg say "$say" --argjson same "$(def sub-same)" --argjson other "$(def sub-other)" '{
  "probe-same":  {description:"probe: inline server with the parent server name", prompt:$say, mcpServers:[{probe:$same}]},
  "probe-other": {description:"probe: inline server with its own name", prompt:$say, mcpServers:[{"probe-sub":$other}]},
  "probe-none":  {description:"probe: control, no inline server", prompt:$say}}')

prompt='Step 1: list every tool name you have that starts with mcp__probe and call each once. Step 2: run these subagents one at a time in the foreground (not background), giving each the task "do as your instructions say": probe-same, then probe-none, then probe-other. Step 3: reply with your own list and results, then each subagent reply verbatim.'

(cd "$work" && PROBE_LAUNCH=env-prefix claude -p --model haiku \
  --setting-sources local --settings "$out/settings.json" \
  --strict-mcp-config --mcp-config "$out/mcp.json" \
  --agents "$agents" --permission-mode bypassPermissions \
  "$prompt" > "$out/model-reply.txt" 2>&1) || true

echo "claude: $(cat "$out/claude-version.txt")   probe dir: $out"
echo; echo "== server processes (start events)"
jq -c 'select(.event=="start") | {pid, tag, env}' "$log"
echo; echo "== tools/call requests: which process served, and the full params"
jq -c 'select(.event=="request" and .raw.method=="tools/call") | {pid, tag, params: .raw.params}' "$log"
echo; echo "== initialize params per process"
jq -c 'select(.event=="request" and .raw.method=="initialize") | {pid, tag, clientInfo: .raw.params.clientInfo, meta: .raw.params._meta}' "$log"
echo; echo "== hooks"
jq -c '{e: .hook_event_name, agent_type, agent_id, tool: .tool_name, agent_transcript_path, hook_env_agent}' "$out/hooks.jsonl"
echo; echo "== exits"; jq -c 'select(.event=="exit") | {pid, tag, t}' "$log"
echo; echo "== model reply"; tail -40 "$out/model-reply.txt"
