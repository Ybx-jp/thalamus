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

## References
- docs/console.md · standing · cites-as-live
- docs/console-jobs-source.md · standing · cites-as-live
