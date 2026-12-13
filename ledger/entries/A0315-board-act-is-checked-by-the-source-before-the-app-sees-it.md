---
id: A0315-board-act-is-checked-by-the-source-before-the-app-sees-it
kind: claim
stated: 2026-12-07T13:35:36-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 01ae2cfd5066b62610889520b24f3aa152f438cb5d18958824f4c1853278380a
---

## Assertion

A board_act call reaches the jobs source only for an action the item listed, with args that are an object; the source's result is the line the model reads, and its event is appended to the session's channel, for the board page to relay to the app, only when the source answered 200 with a result and an object; any refusal appends nothing.

## Scope

metric: what a board_act call can put in front of an app
cohort: every board session whose item lists actions
condition: the console's own tool route; the app checks what it is handed again

## Grounds

- code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "_act" =sha256:6fb521967657050bd007c5401af9b23626aeddd2b885f1b46065f1cb78c6ff06

## Warrant

_act raises before any source call for an action not on the binding or args that are not a dict, raises on a non-200 answer, an empty result or a non-object event, and calls channel_append only after all of those pass.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts
- 2026-12-10T00:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "actCommands" =sha256:5a37ecad4a69155839b8529d0cf8b0f5cc9e9d2365ee6caac81bb390dad4dd34
  note: The board page is removed; the session's act events are relayed to the app by app.html through bridge.js (pollWatch hands actCommands' output to the watching frames as session/act). board_sessions._act, which this entry rests on, is unchanged. The assertion is unaffected but for the page that relays.
- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "_act" =sha256:6fb521967657050bd007c5401af9b23626aeddd2b885f1b46065f1cb78c6ff06
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "_act" =sha256:0dde91e0f619d1e62f69febb62cd9df88aee4ea1bea72af2a58d9aa0e616a345
  note: _act moved to app_sessions.py with the rename of board sessions to app sessions; the tool the assertion calls board_act is now app_act and only the docstring changed. The checks before the source call and before channel_append are unchanged. The assertion is unaffected.

- 2026-12-13T13:40:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "call_tool" =sha256:5e8d69c51276baeef8070d5b50b6dc1160558fcb25599ad05d19a83816154d01
  note: app_act and the item's actions are removed. A session's tools are the ones its source declared, and call_tool relays any of them to the source and appends the source's event to the session's items after checking only its shape and size (A0341).

## References
