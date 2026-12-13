---
id: A0342-an-app-reaches-only-its-own-sessions
kind: claim
stated: 2026-12-13T13:20:59-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 7ff2e5a6c47568237400acc6fdf38e7ba333d27e37a4e9d7b1ecc5516c2626d9
---

## Assertion

An app frame can list, watch, message or open only its own app's sessions: the host page names the app the frame was registered for on every session request, and the console's /api/app/sessions routes answer only for sessions of the app named, so another app's handle is answered 404, which the page reports to the frame as state unknown.

## Scope

metric: which sessions an app frame can list, watch, message or open
cohort: every session message an app frame sends through app.html
condition: the console has no authentication of its own, so a local process can name any app; a session's tool routes take its handle alone and are its MCP server's

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:db9f66f43024ef6954be376ba14cf2837d308b0571f6ac20e21a88f9d2cc5c27
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "pollWatch" =sha256:1ec6a2e7cf12b720bf3eef470d4ca7a5f7622e85e51beebbde391a6252392bd9
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "get" =sha256:98abca2af01ee88a05eb7046e9edc89a796c50cbe9f8d0a47fab27b60998bc7c
- code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "listing" =sha256:df5cf579454095ac291bc7b3c0f0a1c001a90a8f68ee4430839f3faf3a38040c
- code: tests/test_console_app_sessions.py § "test_an_app_reaches_only_its_own_sessions" =sha256:d5c28381b68bad0ac5128a85f93ae158b040766c44c784be888021b94dbc2b86

## Warrant

sessionMessage and pollWatch take the app from the frame's registry entry (r.entry.app, w.app), never from the message, and name it on every app/sessions request; app_routes.handle requires an app id for list, status, where and say, passes it to listing, which keeps only that app's records, and to status, where and say, which call get(handle, app); get raises 404 when the record's app differs; pollWatch answers a 404 with session/state unknown and stops the watch.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-13T13:52:41-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:db9f66f43024ef6954be376ba14cf2837d308b0571f6ac20e21a88f9d2cc5c27
  artifact: sha256:5135e9d01635eb388299f593776641c38c065f270ad73b237e00ce4942236db7
  note: propagated from a moved ground

- 2026-12-13T13:52:41-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "listing" =sha256:df5cf579454095ac291bc7b3c0f0a1c001a90a8f68ee4430839f3faf3a38040c
  artifact: sha256:98ad6a6022d40d5265320ced552f5d5a46fc61d2e8616958c3d1d67dbabea374
  note: propagated from a moved ground

- 2026-12-13T14:00:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:5135e9d01635eb388299f593776641c38c065f270ad73b237e00ce4942236db7
  note: A start now goes to the session's window when asked to open, and a say to a session still starting is retried while it starts; every request still names r.entry.app, the frame's registered app. The assertion is unaffected.

- 2026-12-13T14:00:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "listing" =sha256:98ad6a6022d40d5265320ced552f5d5a46fc61d2e8616958c3d1d67dbabea374
  note: listing gains a key_prefix filter for the source's listing; it still keeps only records whose app is the one named. The assertion is unaffected.

## References
- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
