---
id: A0330-app-html-keeps-an-apps-reported-view-in-its-address
kind: claim
stated: 2026-12-10T00:11:17-08:00
author: cl-master
grade: argued
supersedes: A0325-an-app-reports-its-view-only-from-the-full-page
verbatim_change: the board's tile and full-screen frames are removed, so the full-page-only gate on app/navigate went with them; the view's shape and where app.html keeps it are unchanged
verbatim_sha: 34180015c53658c631acc920c2c042a87a74a6f3369f0e8888373535c7bb1102
---

## Assertion

An app frame's app/navigate with a view of the app path's shape is kept in app.html's address hash after the app id, so a reload or a shared address opens the app on that view; an app/navigate whose view has any other shape is dropped.

## Scope

metric: which views an app frame can report and where a reported view goes
cohort: every app frame app.html renders
condition: the page replaces its history entry rather than adding one, so back leaves the app

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:d8f92e3494e3d87942421ae3dc98bae95becaf1662b7ff0ab331331cf0e39ccb
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "parseAppHash" =sha256:a466d7de3173f311ccbb54ef18a7447789705d0c3e7ecab04fbd2365b7ebc0b2
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "appHash" =sha256:7beb352d46a78f02b164f6fb728f5fe8bd4bd301301202611835786bb5a3d496

## Warrant

routeAppMessage answers app/navigate only when the view matches APP_VIEW; bootAppPage's navigate hook writes appHash(app, view) with history.replaceState, and on load parseAppHash reads the same shape back and bootAppPage passes the view to appFrame, which puts it in the frame's own hash.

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
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:7414e031529f85364a2b4506f99c5d0bab7c48dffb6c2127db8a1c4832d5fd7b
  artifact: sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  note: propagated from a moved ground

- 2026-12-10T14:22:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:d8f92e3494e3d87942421ae3dc98bae95becaf1662b7ff0ab331331cf0e39ccb
  artifact: sha256:07184b5802e31b9ef61b64fd51328be1244f17d23bc68600f0c0aebf4913278d
  note: propagated from a moved ground

- 2026-12-10T14:26:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  note: Only a comment in routeAppMessage changed, naming docs/console-app-source.md for an item's session where it named the old contract; no case, check or return changed. The assertion is unaffected.

- 2026-12-10T14:26:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:07184b5802e31b9ef61b64fd51328be1244f17d23bc68600f0c0aebf4913278d
  note: Only the page's two refusal lines changed, saying the app source where they said the jobs source; the checks and what the page draws are unchanged. The assertion is unaffected.
- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  artifact: sha256:62ad2b6e2bff862ac6628ab54bfe69378eb16870d5dac653729fa6122ec418ec
  note: propagated from a moved ground

- 2026-12-13T13:40:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:62ad2b6e2bff862ac6628ab54bfe69378eb16870d5dac653729fa6122ec418ec
  note: routeAppMessage's app/navigate case is unchanged: a navigate act only for a view matching APP_VIEW, null otherwise; bootAppPage's navigate hook still writes appHash with history.replaceState. The assertion is unaffected.
- 2026-12-13T13:52:41-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:62ad2b6e2bff862ac6628ab54bfe69378eb16870d5dac653729fa6122ec418ec
  artifact: sha256:58a6f3242a1194d35df9db29b9fd60fa5bd957853bc424d8f35ac1c76b2d1529
  note: propagated from a moved ground

- 2026-12-13T14:00:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:58a6f3242a1194d35df9db29b9fd60fa5bd957853bc424d8f35ac1c76b2d1529
  note: Only the session/start case changed, carrying open when the message's open is true; the registry lookup by sending window and every other case are unchanged. The assertion is unaffected.
- 2026-12-31T13:50:27-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:07184b5802e31b9ef61b64fd51328be1244f17d23bc68600f0c0aebf4913278d
  artifact: sha256:71955e975333b4dcbd161bef1a384c082722e450f15a2ca38531dab42955216c
  note: propagated from a moved ground

- 2026-12-31T13:51:42-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:71955e975333b4dcbd161bef1a384c082722e450f15a2ca38531dab42955216c
  note: bootAppPage opens and registers the frame before it reads the app list, and adds the cover; the navigate hook still writes appHash with history.replaceState, and the view parseAppHash reads still goes to appFrame, which puts it in the frame's hash and now also in its query (A0380). The assertion is unaffected.

## References
- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
