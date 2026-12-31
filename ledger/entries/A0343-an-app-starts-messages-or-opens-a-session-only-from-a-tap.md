---
id: A0343-an-app-starts-messages-or-opens-a-session-only-from-a-tap
kind: claim
stated: 2026-12-13T13:21:00-08:00
author: cl-master
grade: argued
supersedes: A0327-an-app-asks-a-session-only-from-a-tap-read-on-arrival
verbatim_change: the grant for a kind of item is replaced by the app list's sessions flag, which a start alone needs; session/ask is session/say, and session/open is covered; the activation read as the message arrives is unchanged
verbatim_sha: b099bfb512558f00b7222d4dc7d93619ff803fc8ac3be9cffd4eec236b1cb5e0
---

## Assertion

An app frame's session/start, session/say and session/open reach the console only when the console page carried a user activation as the message arrived, and a session/start only for an app the source lists with sessions true; a message an app's script sends on its own starts, messages and opens nothing.

## Scope

metric: whether a session/start, session/say or session/open from an app frame reaches the console's session routes
cohort: every app frame app.html renders
condition: activation is navigator.userActivation.isActive, which a click or key in a descendant frame sets on this page; the sessions listing is checked by the page, and the source plans or refuses every start again; session/list and session/watch need no tap

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "userJustActed" =sha256:f712822a4668c834fc670be0a81b300a4442b943ee618e4c5488592b331c56e0
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "hostMessage" =sha256:649cfa7c740cafa47ac635fb230623f7343cf7d514257981430c467c2ae06568
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:db9f66f43024ef6954be376ba14cf2837d308b0571f6ac20e21a88f9d2cc5c27
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionsAllowed" =sha256:44edc9569678909aac3e335abcd64312be3131cccc46fa635caf13a6bbc2228c

## Warrant

hostMessage reads userJustActed(navigator) as its first statement, before routing or awaiting, and passes the mark to sessionMessage for every session act; sessionMessage handles watch, unwatch and list without it, then answers 403 with no request when the mark is false, and for a start also when sessionsAllowed finds the app not listed with sessions === true; only past those does it post to app/sessions or app/sessions/<h>/say, or ask where before changing location. userJustActed is true only while navigator.userActivation.isActive.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-13T13:52:41-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:db9f66f43024ef6954be376ba14cf2837d308b0571f6ac20e21a88f9d2cc5c27
  artifact: sha256:5135e9d01635eb388299f593776641c38c065f270ad73b237e00ce4942236db7
  note: propagated from a moved ground

- 2026-12-13T14:00:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:5135e9d01635eb388299f593776641c38c065f270ad73b237e00ce4942236db7
  note: The tap check still comes before any request for start, say and open. A start with open true now goes to the session's window once it has an id, without a second tap, as part of the start that tap allowed; a say to a starting session is retried within the same tapped message (A0349). The assertion is unaffected.
- 2026-12-31T13:50:27-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionsAllowed" =sha256:44edc9569678909aac3e335abcd64312be3131cccc46fa635caf13a6bbc2228c
  artifact: sha256:be5e1ee349cfa642606b25dbd4afd12da689bc52804f05731b6a3e9f98c97659
  note: propagated from a moved ground

- 2026-12-31T13:51:42-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionsAllowed" =sha256:be5e1ee349cfa642606b25dbd4afd12da689bc52804f05731b6a3e9f98c97659
  note: The function is unchanged; its section carries the comment above appFrame, which gained two lines about the view's query. ensureAppList now asks again after a failure instead of keeping an empty list, so a start still needs a list that names the app with sessions true. The assertion is unaffected.

## References
- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
