---
id: A0314-board-session-terms-come-from-the-source
kind: claim
stated: 2026-12-07T13:35:36-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 9d575d981fb2a25374a49bb6a39d3cb2a164d3681f35f8531eb5f2255de6fbb0
---

## Assertion

The console takes what a board session is for from the item block the jobs source answers: the brief, the kickoff, the tools and the actions. It refuses to start a session whose block carries terms outside their shapes, and it refuses a call to a tool the block did not offer.

## Scope

metric: which board tools a session can call, and where its brief and kickoff come from
cohort: every board session started from an item block
condition: the console's own start and tool routes

## Grounds

- code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "session_terms" =sha256:662147dfbdf05337bc41be92f344bc3eec2168c79f3cbd4bf289c08636e75ac7
- code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "tool" =sha256:154fcfa2663dddb6d996b4b46f85ef5de2461ce98285cc04ac4a2672b10bfbaa

## Warrant

session_terms takes brief, kickoff, tools and actions from the block alone, defaulting tools to none, and raises a 502 for a value outside its shape before start spawns anything; start stores the checked tools on the binding, and tool refuses with 409 any name the binding's tools do not hold.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "session_terms" =sha256:662147dfbdf05337bc41be92f344bc3eec2168c79f3cbd4bf289c08636e75ac7
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "tool" =sha256:154fcfa2663dddb6d996b4b46f85ef5de2461ce98285cc04ac4a2672b10bfbaa
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "session_terms" =sha256:662147dfbdf05337bc41be92f344bc3eec2168c79f3cbd4bf289c08636e75ac7
  note: board_sessions.py is renamed app_sessions.py, and what the assertion calls a board session and the board tools are now an app session and the app_* tools; session_terms moved unchanged. The assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "tool" =sha256:35d7f85e2835ea5949af8ae977164b886ad92610a8709af4d9dd191829d8621e
  note: tool moved to app_sessions.py with the rename of board sessions to app sessions; only its refusal wording changed (an app session, app_<name>). It still refuses with 409 a name the binding's tools do not hold. The assertion is unaffected.

- 2026-12-13T13:40:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0341-an-app-session-is-offered-exactly-the-tools-its-spec-declares · supersedes
  note: The item block is gone, and with it the brief, the kickoff and the actions; a session's tools are the ones its source declares in the spec, and a call to any other name is still refused.

## References
