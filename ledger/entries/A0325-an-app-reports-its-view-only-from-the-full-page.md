---
id: A0325-an-app-reports-its-view-only-from-the-full-page
kind: claim
stated: 2026-12-09T17:39:27-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 1b90ff2240bb4ab3b9b5c20c7a08b83d6b04df9693a044506ec98849aa92aab9
---

## Assertion

Only a frame app.html hosts may send app/navigate, with a view of the app path's shape, and app.html keeps that view in its address hash after the app id, so a reload or a shared address opens the app on it.

## Scope

metric: which frames may report a view and where the reported view goes
cohort: every app frame registered on board.html or app.html
condition: the page replaces its history entry rather than adding one, so back leaves the app

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b367301df43d4f8f41334db94d5101e3653f9e1fd539f382062f29827c184b44
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:dd0ca6a731c02bc5186b1c1ad817ee7666d4ac918d1fa1d1653a5cdd988a5ded
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "parseAppHash" =sha256:a466d7de3173f311ccbb54ef18a7447789705d0c3e7ecab04fbd2365b7ebc0b2

## Warrant

routeAppMessage answers app/navigate only for a registry entry whose mode is page, which only bootAppPage registers, and only when the view matches APP_VIEW; bootAppPage's navigate hook writes appHash(app, view) with history.replaceState, and on load parseAppHash reads the same shape back and appFrame passes the view to the frame's own hash.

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
  note: The only change is the app/call case answering an out-of-shape call; the app/navigate case is unchanged. The assertion is unaffected.
- 2026-12-09T18:47:00-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b8f6846cdcb8dbf4c4a0e9f71baf16b05acf9c501effe8250b5be5e9cb47e15b
  artifact: sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  note: propagated from a moved ground
- 2026-12-09T18:47:09-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  note: routeAppMessage gains the app/tap, app/scopes, session/start and session/open cases, each returning null unless fullPage(entry) holds and the message has an id; no existing case changed. The app/navigate case is unchanged.
- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  artifact: sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
  note: propagated from a moved ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:dd0ca6a731c02bc5186b1c1ad817ee7666d4ac918d1fa1d1653a5cdd988a5ded
  artifact: sha256:9e9bb6f0ae5868e6a5ffff2a37a3c3e4aab4bc04a72c7b88b1818f601dc4c2cb
  note: propagated from a moved ground
- 2026-12-10T00:20:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0330-app-html-keeps-an-apps-reported-view-in-its-address · supersedes
  note: the full-page-only gate on app/navigate is gone with the board's tiles; the view's shape and where app.html keeps it are unchanged.

## References
