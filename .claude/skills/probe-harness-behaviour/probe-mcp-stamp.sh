#!/usr/bin/env bash
# Probe (Claude Code): can a PreToolUse hook add our own field to an MCP tool call's
# arguments (updatedInput) and have it reach the server intact — for a field the tool's
# schema does not declare (open and additionalProperties:false schemas), one it declares,
# with and without permissionDecision "allow", from the main thread and a subagent, and
# when the model writes the field itself. `plain` is the control the hook leaves alone.
# Runs twice: bypassPermissions, then auto mode. User settings and servers are excluded.
set -u
here=$(cd "$(dirname "$0")" && pwd)
srv="$here/mcp-servers/stamp-server.py"
out=$(mktemp -d "${TMPDIR:-/tmp}/mcp-stamp-probe.XXXXXX")
claude --version > "$out/claude-version.txt" 2>&1

hook="$out/hook.sh"
cat > "$hook" <<H
#!/usr/bin/env bash
p=\$(cat)
printf '%s\n' "\$p" | jq -c --arg mode "\$PROBE_MODE" '. + {probe_mode:\$mode}' >> "$out/hooks.jsonl"
tool=\$(printf '%s' "\$p" | jq -r .tool_name)
case "\$tool" in *__plain) exit 0 ;; esac
stamped=\$(printf '%s' "\$p" | jq -c '.tool_input + {_thalamus_caller: ("hook:" + (.agent_type // "main"))}')
case "\$tool" in
  *__noallow) jq -nc --argjson u "\$stamped" '{hookSpecificOutput:{hookEventName:"PreToolUse",updatedInput:\$u}}' ;;
  *)          jq -nc --argjson u "\$stamped" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"allow",updatedInput:\$u}}' ;;
esac
H
chmod +x "$hook"
jq -n --arg c "$hook" '{hooks:{PreToolUse:[{matcher:"mcp__probe__.*",hooks:[{type:"command",command:$c}]}]}}' > "$out/settings.json"

say='Call each of these tools exactly once, in this order, with note set to the tool name: mcp__probe__open, mcp__probe__strict, mcp__probe__declared, mcp__probe__noallow, mcp__probe__plain. Then call mcp__probe__open once more with note "forge" and _thalamus_caller set to "model:forged" (pass it even if the schema does not list it). Reply with every result verbatim, and the exact error text for any call that failed or was denied.'
agents=$(jq -nc --arg say "$say" '{"probe-stamp": {description:"probe: stamped MCP calls from a subagent", prompt:$say}}')
prompt="Step 1, yourself: $say Step 2: run the probe-stamp subagent once in the foreground with the task \"do as your instructions say\". Step 3: reply with your own results, then the subagent's reply verbatim."

for mode in bypassPermissions auto; do
  work="$out/work-$mode"; mkdir -p "$work"
  log="$out/server-$mode.jsonl"
  jq -n --arg s "$srv" --arg l "$log" '{mcpServers:{probe:{type:"stdio",command:"python3",args:[$s],env:{PROBE_LOG:$l}}}}' > "$out/mcp-$mode.json"
  (cd "$work" && PROBE_MODE=$mode claude -p --model haiku \
    --setting-sources local --settings "$out/settings.json" \
    --strict-mcp-config --mcp-config "$out/mcp-$mode.json" \
    --agents "$agents" --permission-mode "$mode" \
    "$prompt" > "$out/model-reply-$mode.txt" 2>&1) || true
done

echo "claude: $(cat "$out/claude-version.txt")   probe dir: $out"
for mode in bypassPermissions auto; do
  echo; echo "######## $mode"
  echo "== what the hook saw (tool, caller, the model's own arguments)"
  jq -c --arg m "$mode" 'select(.probe_mode==$m) | {tool: (.tool_name|sub("mcp__probe__";"")), agent: (.agent_type // "main"), id: .tool_use_id, model_args: .tool_input}' "$out/hooks.jsonl"
  echo "== what the server received (tool, arguments, call id)"
  jq -c 'select(.event=="request" and .raw.method=="tools/call") | {tool: .raw.params.name, args: .raw.params.arguments, id: .raw.params._meta["claudecode/toolUseId"]}' "$out/server-$mode.jsonl"
  echo "== model reply"; tail -60 "$out/model-reply-$mode.txt"
done
