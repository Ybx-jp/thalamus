---
id: A0327-an-app-asks-a-session-only-from-a-tap-read-on-arrival
kind: claim
stated: 2026-12-09T18:49:53-08:00
author: cl-master
grade: argued
supersedes: A0324-an-app-starts-a-session-only-from-a-tap-and-with-a-sessions-grant-on-either-host
verbatim_sha: 7dc996db35235423b0761ac7e99d558b6cde3b32dc5d0709a03d2e122e066124
---

## Assertion

A page hosting an app full screen sends the app's question to a session, and starts the session for it, only when the app holds a sessions grant for that kind of item and a person has just tapped in the page or a frame inside it; a message an app's script sends on its own reaches no session.

## Scope

metric: whether a session/ask message from an app frame reaches the console's start and say routes
cohort: every app's full-screen frame on board.html and its full-page frame on app.html
condition: the tap is read from navigator.userActivation, which a click or key in a descendant frame sets on this page; the console and the jobs source check the grant again on their side

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "userJustActed" =sha256:beea282d498fbfb47a712dfa1a4a87b342486bb73fc1129d43944ccb47ada94a
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionGranted" =sha256:7db76db42466e4c4e059e54f6c107297a365449ca51e95cf3fb052c4f69cdd27
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "hostMessage" =sha256:d74f8f1aa44512b42dc24076c8af94c4b3b243113bc5dd3130f2fab46305e1ba
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:032ae07f3bebeaf65bea7c60d9ed23bb0ac529e88188790e993329bcc4b0a90f
- entry: A0326-app-taps-go-only-from-a-tap · distinguishes

## Warrant

hostMessage reads userJustActed as its first statement, before routing the message or awaiting anything, and passes that mark to sessionMessage for every session act; sessionMessage returns with an error state, posting nothing to the console, when sessionGranted finds no sessions grant naming the item's kind for the sending app in the source's app list, and for session/ask when the mark is false; only past both does it call the console's board/session and say routes. userJustActed is true only while navigator.userActivation.isActive.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts
- 2026-12-10T00:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
  note: The session cases no longer check fullPage, which went with the board's tiles; app.html's frame was always a full page, and the tap mark and the grant this entry rests on are checked in hostMessage and sessionMessage, unchanged. The cohort is now app.html's frames alone. The assertion is unaffected.
- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:032ae07f3bebeaf65bea7c60d9ed23bb0ac529e88188790e993329bcc4b0a90f
  artifact: sha256:b0f3cb8b9b9e81f3ff52695458e5d62b317355c3d6875a70cf4decaf7eec79ae
  note: propagated from a moved ground

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:b0f3cb8b9b9e81f3ff52695458e5d62b317355c3d6875a70cf4decaf7eec79ae
  note: sessionMessage now posts to the console's app/session and app/session/<binding>/say where it posted to board/session, with the rename of board sessions to app sessions; the grant and tap checks are unchanged. The assertion is unaffected.
- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "userJustActed" =sha256:beea282d498fbfb47a712dfa1a4a87b342486bb73fc1129d43944ccb47ada94a
  artifact: sha256:f712822a4668c834fc670be0a81b300a4442b943ee618e4c5488592b331c56e0
  note: propagated from a moved ground

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionGranted" =sha256:7db76db42466e4c4e059e54f6c107297a365449ca51e95cf3fb052c4f69cdd27
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "hostMessage" =sha256:d74f8f1aa44512b42dc24076c8af94c4b3b243113bc5dd3130f2fab46305e1ba
  artifact: sha256:649cfa7c740cafa47ac635fb230623f7343cf7d514257981430c467c2ae06568
  note: propagated from a moved ground

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:b0f3cb8b9b9e81f3ff52695458e5d62b317355c3d6875a70cf4decaf7eec79ae
  artifact: sha256:db9f66f43024ef6954be376ba14cf2837d308b0571f6ac20e21a88f9d2cc5c27
  note: propagated from a moved ground

- 2026-12-13T13:40:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0343-an-app-starts-messages-or-opens-a-session-only-from-a-tap · supersedes
  note: The grant for a kind of item and sessionGranted are gone; a start needs the app list's sessions flag, and the activation read on arrival now gates session/start, session/say and session/open.

## References
