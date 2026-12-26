---
id: A0278-console-blocked-means-claude-code-is-waiting-on-a-human
kind: claim
stated: 2026-11-29T10:42:46-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 5f724f58351bef7b27e0674648b0ccba3f081814b8e5cf31514664249210d67c
---

## Assertion

The console marks a Claude Code window blocked only when the session's own descriptor reports status `waiting`, which Claude Code sets while the session is stopped on something only the operator can give, a permission prompt among them; the read view's waiting-on-you banner and the roster's needs-you pill both rest on that field and on nothing inferred from timing.

## Scope

metric: whether `blocked` on a window row is true exactly while the Claude Code session in it is held at a prompt that needs the operator
cohort: Claude Code 2.1.332 sessions whose descriptor the console can read
condition: Claude Code only; a codex row's `blocked` is None (not known), and a row whose descriptor is out of reach is unobserved

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "attach_blocked" =sha256:2ab501524f43b4d966b8186b26989182ab6f4567d5ba7c76b4e6ee556b81d143
- source: claude-code-agent-view-session-status · §List sessions as JSON

## Warrant

The reference gives the live session's `status` as one of busy, waiting or idle, and names a permission prompt among the things `waitingFor` reports when the status is `waiting`. Measured on 2.1.332 on 2026-11-29 in a throwaway tmux session with hooks and MCP off: while a Bash permission prompt was on screen the descriptor's status was `waiting`, and after approving and finishing it was `idle`. `attach_blocked` sets `blocked` from `status == waiting` and from nothing else, so a true `blocked` is the harness's own statement that the session waits on the operator, and the client can print it as a fact.

## Backing

- source: claude-code-agent-view-session-status · §List sessions as JSON
  speaker: Anthropic
  quote: […] "Process ID and one of `busy`, `waiting`, or `idle`" […]
- source: claude-code-agent-view-session-status · §List sessions as JSON
  speaker: Anthropic
  quote: […] "What the session is blocked on: `permission prompt` for an approval" […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-25T13:34:04-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "attach_blocked" =sha256:2ab501524f43b4d966b8186b26989182ab6f4567d5ba7c76b4e6ee556b81d143
  artifact: sha256:72cb4a4e83bccd16ff80e78db8c9a7d7e2b8a1c6d3ca49d913c311748b292cd2
  note: propagated from a moved ground

- 2026-12-25T13:35:26-08:00 · corroborated · grade: argued · author: architect
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "attach_blocked" =sha256:72cb4a4e83bccd16ff80e78db8c9a7d7e2b8a1c6d3ca49d913c311748b292cd2
  note: attach_blocked now also reads status `shell`, wording it `idle`. `blocked` is still set from `status == waiting` and nothing else, so the assertion is unaffected.

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/static/app.js · standing · cites-as-live
