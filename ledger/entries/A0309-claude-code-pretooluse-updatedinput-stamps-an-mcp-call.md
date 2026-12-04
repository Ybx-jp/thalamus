---
id: A0309-claude-code-pretooluse-updatedinput-stamps-an-mcp-call
kind: claim
stated: 2026-12-03T21:37:00-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 138c9e88ba251cfc09b78c8aa45fab20a507a8dbf602e3e4172e8cfdfe0b418f
---

## Assertion

In Claude Code the updatedInput a PreToolUse hook returns for an MCP tool call is the arguments the server receives, from the main thread and from a subagent alike: a field the tool's input schema does not declare arrives intact even under additionalProperties false, and the hook's value for a field replaces the one the model wrote. In auto mode such a changed call goes through only when the hook also returns permissionDecision allow; without it the call is denied, and so can be another call of the same response.

## Scope

metric: what an MCP server receives when a PreToolUse hook rewrites a tool call's input, and whether the call runs
cohort: Claude Code PreToolUse command hooks from a settings file matching mcp__ tools of a stdio server
condition: measured on Claude Code 2.1.336, 2026-12-03, claude -p on haiku with user settings and user MCP servers excluded, once under bypassPermissions and once under auto. A stdio server echoed the arguments of five tools whose schemas differed only in an open object, additionalProperties false, and a declared _thalamus_caller property; the hook added _thalamus_caller set from the payload's agent_type, with permissionDecision allow on four tools and none on one, and left a fifth unchanged as the control. The main thread and one --agents subagent each called every tool once and the open tool again writing _thalamus_caller themselves. Every rewritten call that ran reached the server with the hook's value, hook:main or hook:probe-stamp, in both modes and for all three schemas; both model-written values were replaced; the control arrived unchanged. Under auto the call without allow was denied for the main thread and the subagent, and the main thread's control call, in the same response, was denied with it.

## Grounds

- source: claude-code-hooks-pretooluse-updatedinput · §PreToolUse decision control
- entry: A0296-claude-code-runs-a-pretooluse-updatedinput · cites-as-live
- entry: A0201-claude-code-subagent-hooks-run-with-the-sessions-persona-env · cites-as-live

## Warrant

The reference defines updatedInput as replacing the whole tool input and warns that auto mode can deny a changed call that carries no permission decision (A0296); it does not say whether an MCP server receives a field the tool's schema does not declare, or which calls auto mode lets a hook change, and the probe settles both for MCP tools. The payload's agent_type names the subagent a hook fires in (A0201), so a hook can stamp each memory call with the agent that made it and the server can resolve its scope per call instead of from its own start, the fix #165 needs.

## Backing

- source: claude-code-hooks-pretooluse-updatedinput · §PreToolUse decision control
  speaker: Anthropic
  quote: […] "Replaces the entire input object, so include unchanged fields alongside modified ones." […]
- source: claude-code-hooks-pretooluse-updatedinput · §PreToolUse decision control
  speaker: Anthropic
  quote: […] "With no `permissionDecision`, [auto mode can deny the changed call](#pretooluse-updatedinput-in-auto-mode)" […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
