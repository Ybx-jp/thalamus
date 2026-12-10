---
id: A0322-an-app-frame-is-sandboxed-and-routed-by-its-window-on-either-host
kind: claim
stated: 2026-12-09T17:35:54-08:00
author: cl-master
grade: argued
supersedes: A0264-an-app-widget-frame-is-sandboxed-and-routed-by-its-window
verbatim_change: the cohort widens from the board's widgets to every app frame on board.html or app.html, since both pages now host frames through the same code in bridge.js; the sandbox and the routing by sending window are unchanged
verbatim_sha: caebf84dcd143b10f80bf3734ae60b5d27594dfb30d58f5a6068439cb8fffb9c
---

## Assertion

A page that hosts an app, the board or app.html's full page, embeds the app in an iframe whose sandbox allows scripts and nothing else, so the app runs in an opaque origin, and the page acts on a message only when it comes from one of its own registered app frames, finding the app by the sending window and never by anything the message says.

## Scope

metric: what an app frame is allowed by its sandbox, and how the hosting page decides which app a message speaks for
cohort: every app frame board.html or app.html renders, as a tile, full screen or full page
condition: the frame-src policy that keeps a registered frame from navigating to another origin lives in each host page and is measured there; the server-side grant is the jobs source's

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appFrame" =sha256:6e72694e6ca6aa50ad2660022881da3e596912138d04b904f6206336a7b2fe77
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b367301df43d4f8f41334db94d5101e3653f9e1fd539f382062f29827c184b44

## Warrant

appFrame sets sandbox to allow-scripts alone, which leaves out allow-same-origin and so gives the frame an opaque origin; routeAppMessage looks the sender up in the registry keyed by contentWindow and returns null for any window it does not hold, and the app it acts for is the registry entry's, not a field of the message. Both pages' message listeners hand every event to hostMessage, which acts only on what routeAppMessage returns.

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
  note: The only change is the app/call case answering an out-of-shape call (call-refused); the app is still taken from the registry entry of the sending window. The assertion is unaffected.
- 2026-12-09T18:47:00-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b8f6846cdcb8dbf4c4a0e9f71baf16b05acf9c501effe8250b5be5e9cb47e15b
  artifact: sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  note: propagated from a moved ground
- 2026-12-09T18:47:09-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  note: routeAppMessage gains the app/tap, app/scopes, session/start and session/open cases, each returning null unless fullPage(entry) holds and the message has an id; no existing case changed. The entry is still found by registry.get(source) before any case.
- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appFrame" =sha256:6e72694e6ca6aa50ad2660022881da3e596912138d04b904f6206336a7b2fe77
  artifact: sha256:6ed7974e1470290da969c4345fc357f73f42e8ff4afd231be21a746aa3e16677
  note: propagated from a moved ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  artifact: sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
  note: propagated from a moved ground
- 2026-12-10T00:20:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0328-app-html-sandboxes-its-frame-and-routes-by-window · supersedes
  note: the Assertion named the board as a host; app.html is now the only page that hosts an app frame. The sandbox and the routing by sending window are unchanged.

## References
