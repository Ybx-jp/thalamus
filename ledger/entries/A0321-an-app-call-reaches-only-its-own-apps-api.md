---
id: A0321-an-app-call-reaches-only-its-own-apps-api
kind: claim
stated: 2026-12-09T17:32:19-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 477702a5c43ad3c4c22139793649ea615cfc9b788124dc0d6553893a4bd803d1
---

## Assertion

A frame's app/call reaches only the source's apps/<app>/api/<path> for the app the frame was registered for, never one the message names; a path that could leave that API, a method other than GET or POST, a non-object or oversized POST body, or a call past the write bucket or the in-flight cap is answered without any request.

## Scope

metric: which source path an app/call message causes the host page to request, if any
cohort: every app frame registered on board.html or app.html
condition: the source's token is attached by the console's proxy, never by the page; the source checks the call again on its side

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b367301df43d4f8f41334db94d5101e3653f9e1fd539f382062f29827c184b44
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "callRequest" =sha256:7dfefe1cb4af4db3164f5f9960b02eebbdb4362ed5b995da45495dfbed4eafad
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "callGate" =sha256:f5da762236ce2050a95a11189695fdc96c575e9c2b10b8712c13f4feacd60291
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appCall" =sha256:72cf8e88fa5d5cb30af6954b7e63658f372d663303a077cd3e8d356ac98dcabb

## Warrant

routeAppMessage looks the sending window up in the registry and takes the app from that entry, then accepts app/call only when callRequest returns a request, which requires GET or POST, a path matching APP_PATH (no .., no //, no leading slash), a query of the forwarder's characters, no GET body and a POST body that is a JSON object within CALL_BODY_BYTES; appCall builds the URL from the entry's app and that path only, and posts a refusal without fetching when callGate denies the call.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-09T17:45:24-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b367301df43d4f8f41334db94d5101e3653f9e1fd539f382062f29827c184b44
  artifact: sha256:b8f6846cdcb8dbf4c4a0e9f71baf16b05acf9c501effe8250b5be5e9cb47e15b
  note: propagated from a moved ground
- 2026-12-09T17:45:24-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b8f6846cdcb8dbf4c4a0e9f71baf16b05acf9c501effe8250b5be5e9cb47e15b
  note: routeAppMessage now routes an app/call out of shape as call-refused, which hostMessage answers 400 without a request; before, it was dropped unanswered. That makes the assertion's 'answered without any request' hold for every refused call. Unaffected otherwise.
- 2026-12-09T18:47:00-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b8f6846cdcb8dbf4c4a0e9f71baf16b05acf9c501effe8250b5be5e9cb47e15b
  artifact: sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  note: propagated from a moved ground
- 2026-12-09T18:47:09-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  note: routeAppMessage gains the app/tap, app/scopes, session/start and session/open cases, each returning null unless fullPage(entry) holds and the message has an id; no existing case changed. The app/call case and callRequest are unchanged.
- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  artifact: sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
  note: propagated from a moved ground
- 2026-12-10T00:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
  note: The board's widget messages (app/ready, app/write, app/open, app/run, app/resize) and every fullPage gate are removed; the registry lookup by sending window and the app/call case are unchanged. board.html is gone, so the cohort is now app.html's frames alone. The assertion is unaffected.
- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
  artifact: sha256:7414e031529f85364a2b4506f99c5d0bab7c48dffb6c2127db8a1c4832d5fd7b
  note: propagated from a moved ground

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:7414e031529f85364a2b4506f99c5d0bab7c48dffb6c2127db8a1c4832d5fd7b
  note: routeAppMessage changed only in the comment lines its section carries after the function, which now name app_sessions and app_items where they named board_sessions and board_items; the code is unchanged. Moved by the rename of board sessions to app sessions; the assertion is unaffected.
- 2026-12-10T14:22:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:7414e031529f85364a2b4506f99c5d0bab7c48dffb6c2127db8a1c4832d5fd7b
  artifact: sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  note: propagated from a moved ground

- 2026-12-10T14:22:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appCall" =sha256:72cf8e88fa5d5cb30af6954b7e63658f372d663303a077cd3e8d356ac98dcabb
  artifact: sha256:8b37644af9988309ba691b24cfd459e1b58b54139ad7791e3a780e3057d079a3
  note: propagated from a moved ground

- 2026-12-10T14:26:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  note: Only a comment in routeAppMessage changed, naming docs/console-app-source.md for an item's session where it named the old contract; no case, check or return changed. The assertion is unaffected.

- 2026-12-10T14:26:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appCall" =sha256:8b37644af9988309ba691b24cfd459e1b58b54139ad7791e3a780e3057d079a3
  note: appCall requests api/source/apps/<app>/api/<path> where it requested api/jobs/apps/..., following the console proxy's rename to /api/source/; the app is still the registered one and every gate before the request is unchanged. The assertion is unaffected.
- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  artifact: sha256:62ad2b6e2bff862ac6628ab54bfe69378eb16870d5dac653729fa6122ec418ec
  note: propagated from a moved ground

- 2026-12-13T13:40:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:62ad2b6e2bff862ac6628ab54bfe69378eb16870d5dac653729fa6122ec418ec
  note: The host was rewritten around sessions a source plans: routeAppMessage loses the item, tap and grant cases and gains session/list, session/watch, session/say and session/open. The registry lookup by sending window and the app/call case are unchanged, and callRequest, callGate and appCall are byte-identical. The assertion is unaffected.
- 2026-12-13T13:52:41-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:62ad2b6e2bff862ac6628ab54bfe69378eb16870d5dac653729fa6122ec418ec
  artifact: sha256:58a6f3242a1194d35df9db29b9fd60fa5bd957853bc424d8f35ac1c76b2d1529
  note: propagated from a moved ground

- 2026-12-13T14:00:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:58a6f3242a1194d35df9db29b9fd60fa5bd957853bc424d8f35ac1c76b2d1529
  note: Only the session/start case changed, carrying open when the message's open is true; the registry lookup by sending window and every other case are unchanged. The assertion is unaffected.

## References
- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
