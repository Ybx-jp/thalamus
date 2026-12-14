---
id: A0308-claude-code-subagent-mcp-calls-reach-the-sessions-server
kind: claim
stated: 2026-12-03T21:36:45-08:00
author: architect
grade: measured
supersedes: none
verbatim_sha: 50c251e0b3639c60269c50dcf3d9ae37bf6835ca82c11ffd612188e00cc37942
---

## Assertion

In Claude Code a subagent runs inside its session's process and its MCP tool calls go to the session's own server processes, so the thalamus server, whose scope is fixed at its start, serves an expert subagent's memory calls under the session's pin. An inline server in the subagent's definition starts as a separate process when the subagent starts, but one that shares a session server's name never serves the subagent, whose calls to that name still reach the session's process, and one with its own name adds its tools beside the session's, which the subagent keeps.

## Scope

metric: which MCP server process serves a tool call a Claude Code subagent makes, and what an inline server in the subagent's definition changes about it
cohort: Claude Code sessions with a stdio MCP server configured for the session and subagents with and without inline mcpServers
condition: measured on Claude Code 2.1.336, 2026-12-03, claude -p on haiku with user settings and user MCP servers excluded (--setting-sources local, --strict-mcp-config), a stdio server named probe for the session and three --agents subagents: probe-same with an inline server also named probe, probe-other with an inline server named probe-sub, probe-none with none, each server logging its pid, environment and raw requests. Three server processes started; all four calls to mcp__probe__whoami, the main thread's and each subagent's, reached the session's process; the probe-same inline process received initialize and tools/list and no call; probe-other listed both mcp__probe__whoami and mcp__probe-sub__whoami and its own call reached its own process. A running pinned session showed one claude process and one thalamus-mcp child, and no process for the background expert subagent it had started and not yet closed.

## Grounds

- code: src/thalamus/harness/mcp_server.py § "SCOPE" =sha256:5f1664a6409820aad355a35d58176038e6b3b2fde3e687f9673693f4f7101118
- entry: A0001-pinned-scope-is-resolved-once-at-process-start · cites-as-live
- source: claude-code-subagents-scope-mcp · §Scope MCP servers to a subagent

## Warrant

The server binds its scope once at import (A0001), so whichever process receives a call decides the scope it is served under. The probe shows that a subagent's call to a server name the session configures reaches the session's process whether or not the subagent declares a server of that name, so an expert subagent's mcp__thalamus__ calls are served under the session's pin; the reference documents inline servers as started for the subagent and is silent on a name collision, which the probe settles. The fix this constrains is #165.

## Backing

- source: claude-code-subagents-scope-mcp · §Scope MCP servers to a subagent
  speaker: Anthropic
  quote: […] "Inline servers defined here are connected when the subagent starts" […]
- source: claude-code-subagents-scope-mcp · §Scope MCP servers to a subagent
  speaker: Anthropic
  quote: […] "String references share the parent session's connection." […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-14T00:00:58-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/mcp_server.py § "SCOPE" =sha256:5f1664a6409820aad355a35d58176038e6b3b2fde3e687f9673693f4f7101118
  artifact: sha256:3213150e0a14894a59fe2d86730d22df877479f54a279d140327777f0dd16672
  note: propagated from a moved ground
- 2026-12-14T00:01:22-08:00 · corroborated · grade: measured · author: cl-master
  evidence: code: src/thalamus/harness/mcp_server.py § "SCOPE" =sha256:3213150e0a14894a59fe2d86730d22df877479f54a279d140327777f0dd16672
  note: The SCOPE binding is unchanged; the section now also holds the new ROOM and ROOM_RECALL bindings after it, which change neither which process serves a call nor the scope that process is bound to. The assertion is unaffected.

## References
