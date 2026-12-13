---
id: A0339-an-app-session-starts-from-a-spec-only-the-source-writes
kind: claim
stated: 2026-12-13T13:20:48-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 2df4dfc425fb48016a546c6a5ebfda42d9fb83c281e7861aff41904de262f9cc
---

## Assertion

An app frame starts a session only by sending a request, a JSON object of at most 8 KB, which the console hands with the frame's app to the source's sessions/plan; the session started is the one the source's spec describes, after the console has checked that its scope is one it offers, that its directory is one it offers or a git worktree of one, and the size of every field. Nothing the frame sends becomes the session's scope, directory, instructions, context or tools.

## Scope

metric: where the scope, directory, texts and tools of a session started from an app frame come from
cohort: every session/start an app frame sends through app.html, and every POST to /api/app/sessions
condition: the console has no authentication of its own, so a local process posting to /api/app/sessions is planned by the source the same way; the source decides what a request may become

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "startRequest" =sha256:f03d8c9c601e548bcb39c9b21de6a4940ecd275f0b11cf6b1f2051ec28d77b5a
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "plan" =sha256:bb546085497c276af2206ae2c77be1057047ca998f9bbd18b35e8f69859b1bb2
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "check_spec" =sha256:ad108786e656ddb3ad3226502826c362106ff84216fcdb598a0ce5cd61c6831e
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "_dir" =sha256:ecdf8c08d889a2b4dc7ab8b58b27cd714ff58500c5a109b8b880c6ff05458a89
- code: tests/test_console_app_sessions.py § "test_a_frame_start_asks_the_source_to_plan_it" =sha256:d9dab64d2fd6b21c429588bbdc49d75e1389005d4a71ec4a1771de609188e910

## Warrant

startRequest accepts a session/start's request only as an object within REQUEST_MAX_BYTES, and the page posts it as {app, request} with the app taken from the frame's registry entry; plan refuses a request that is not an object within MAX_REQUEST, posts {app, request} to the source's sessions/plan, and passes only the answer's spec to start, which runs check_spec before writing or spawning anything; check_spec refuses a scope outside known_scopes, a dir _dir finds neither among offered_dirs nor among the git worktrees of one, and any text, key, label or tool list past its limit. The test shows the source receiving the request and the session taking the spec's scope.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
