---
id: A0328-app-html-sandboxes-its-frame-and-routes-by-window
kind: claim
stated: 2026-12-10T00:11:16-08:00
author: cl-master
grade: argued
supersedes: A0322-an-app-frame-is-sandboxed-and-routed-by-its-window-on-either-host
verbatim_change: the board's tile and full-screen frames are removed, so app.html is the one page that hosts an app frame; the sandbox and the routing by sending window are unchanged
verbatim_sha: 5f5e973121ad2b2714ec98b4b5b802a4c1a41a94f23fdd3de1ce4421c53be19a
---

## Assertion

app.html embeds the app it shows in an iframe whose sandbox allows scripts and nothing else, so the app runs in an opaque origin, and acts on a message only when it comes from the app frame it registered, finding the app by the sending window and never by anything the message says.

## Scope

metric: what an app frame is allowed by its sandbox, and how the hosting page decides which app a message speaks for
cohort: every app frame app.html renders
condition: the frame-src policy that keeps a registered frame from navigating to another origin is app.html's and is measured there; the server-side grant is the jobs source's

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appFrame" =sha256:6ed7974e1470290da969c4345fc357f73f42e8ff4afd231be21a746aa3e16677
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "registerFrame" =sha256:97677f906bb5dcf71080d67a15b2f033bf7bafb87005daf36be4c63de85ea34e
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503

## Warrant

appFrame sets sandbox to allow-scripts alone, which leaves out allow-same-origin and so gives the frame an opaque origin; registerFrame keys the registry by the frame's contentWindow and records the app the frame was opened for; routeAppMessage looks the sender up in that registry and returns null for any window it does not hold, and the app it acts for is the registry entry's, not a field of the message. app.html's message listener hands every event to hostMessage, which acts only on what routeAppMessage returns.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
  artifact: sha256:7414e031529f85364a2b4506f99c5d0bab7c48dffb6c2127db8a1c4832d5fd7b
  note: propagated from a moved ground

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:7414e031529f85364a2b4506f99c5d0bab7c48dffb6c2127db8a1c4832d5fd7b
  note: routeAppMessage changed only in the comment lines its section carries after the function, which now name app_sessions and app_items where they named board_sessions and board_items; the code is unchanged. Moved by the rename of board sessions to app sessions; the assertion is unaffected.
- 2026-12-10T14:22:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appFrame" =sha256:6ed7974e1470290da969c4345fc357f73f42e8ff4afd231be21a746aa3e16677
  artifact: sha256:d64d56cfd3c733fabaaa755b66199ffa3b1099baec3efd51156fe77cb9d496d5
  note: propagated from a moved ground

- 2026-12-10T14:22:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:7414e031529f85364a2b4506f99c5d0bab7c48dffb6c2127db8a1c4832d5fd7b
  artifact: sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  note: propagated from a moved ground

- 2026-12-10T14:26:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appFrame" =sha256:d64d56cfd3c733fabaaa755b66199ffa3b1099baec3efd51156fe77cb9d496d5
  note: appFrame's src is api/source/apps/<app>/files/index.html where it was api/jobs/apps/..., following the console proxy's rename to /api/source/; the sandbox attribute is still allow-scripts alone. The assertion is unaffected.

- 2026-12-10T14:26:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  note: Only a comment in routeAppMessage changed, naming docs/console-app-source.md for an item's session where it named the old contract; no case, check or return changed. The assertion is unaffected.
- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  artifact: sha256:62ad2b6e2bff862ac6628ab54bfe69378eb16870d5dac653729fa6122ec418ec
  note: propagated from a moved ground

- 2026-12-13T13:40:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:62ad2b6e2bff862ac6628ab54bfe69378eb16870d5dac653729fa6122ec418ec
  note: routeAppMessage's cases changed with the host's rewrite (the item, tap and grant cases are gone, session cases are added), but it still returns null for a window the registry does not hold and acts for the registry entry's app; appFrame and registerFrame are unchanged. The assertion is unaffected.
- 2026-12-13T13:52:41-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:62ad2b6e2bff862ac6628ab54bfe69378eb16870d5dac653729fa6122ec418ec
  artifact: sha256:58a6f3242a1194d35df9db29b9fd60fa5bd957853bc424d8f35ac1c76b2d1529
  note: propagated from a moved ground

- 2026-12-13T14:00:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:58a6f3242a1194d35df9db29b9fd60fa5bd957853bc424d8f35ac1c76b2d1529
  note: Only the session/start case changed, carrying open when the message's open is true; the registry lookup by sending window and every other case are unchanged. The assertion is unaffected.
- 2026-12-31T13:50:27-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appFrame" =sha256:d64d56cfd3c733fabaaa755b66199ffa3b1099baec3efd51156fe77cb9d496d5
  artifact: sha256:74f8d8b1a2712409fc2fbd475790f9731955eb9d9ebd4d6c7bd56060fe6a8a8c
  note: propagated from a moved ground

- 2026-12-31T13:51:42-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appFrame" =sha256:74f8d8b1a2712409fc2fbd475790f9731955eb9d9ebd4d6c7bd56060fe6a8a8c
  note: appFrame puts the view in the frame's address as ?view= as well as in the hash; the sandbox attribute is still allow-scripts alone. app.html now registers the frame before the source's list has answered, and still finds an app only by the sending window. The assertion is unaffected.

## References
- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
