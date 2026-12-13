---
id: A0331-app-taps-go-only-from-a-tap-under-the-grant
kind: claim
stated: 2026-12-10T00:11:17-08:00
author: cl-master
grade: argued
supersedes: A0326-app-taps-go-only-from-a-tap
verbatim_change: the board's tile frames are removed, so the full-page-only gate (fullPage) went with them; the grant, the activation, the tap's route and the binding check are unchanged
verbatim_sha: 2260fb85603ed07294225477e7111071a9851ea21bab36d7877e79b3832fb53a
---

## Assertion

An app frame's app/tap, session/start and session/open reach the console only when the app holds the sessions grant for the item's kind and the console page carried a user activation as the message arrived; a tap is sent only to the console's own board/items/<kind>/<id>/do; session/open sends the console to a binding's session only when the console says that binding was started for the item named; session/console likewise sends the console page to the item's session only when that activation is present.

## Scope

metric: whether a frame's app/tap, session/start or session/open message causes the host page to request anything of the console, and whether a session/console message sends the console page anywhere
cohort: every app frame app.html renders
condition: activation is navigator.userActivation.isActive on the console page; the console and the source check the item, scope and grant again; that the console records a tap before relaying it to the source is A0319's

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "tapRequest" =sha256:565f6de43a5b3b575e589931837eac87246a12bbbe2cec7b4cdce0e1a0feac72
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "hostMessage" =sha256:d74f8f1aa44512b42dc24076c8af94c4b3b243113bc5dd3130f2fab46305e1ba
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "itemMessage" =sha256:c1560897cf506d3dba4092e183882086b0e37aa6ded7bd255648baebf426059e
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:032ae07f3bebeaf65bea7c60d9ed23bb0ac529e88188790e993329bcc4b0a90f
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionWhere" =sha256:8a5cdf14601dfaae6e0f1b10d233773f39cf3a85db2667602179f799785155ea
- code: packages/thalamus-console/src/thalamus_console/board_items.py § "where" =sha256:b90310058bba86e753c940bf96b08d7e5957dae307c47db2dfbc9af21bada475
- code: packages/thalamus-console/src/thalamus_console/board_routes.py § "handle" =sha256:f30b79a439b70e38692e322fe4f162802ccdca202a7afa1bf43e8502d73fdebe
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "userJustActed" =sha256:beea282d498fbfb47a712dfa1a4a87b342486bb73fc1129d43944ccb47ada94a
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionGranted" =sha256:7db76db42466e4c4e059e54f6c107297a365449ca51e95cf3fb052c4f69cdd27

## Warrant

routeAppMessage returns tap, session-start and session-open only when the message has an id, with tapRequest checking the item, action, scope and text shapes; hostMessage reads userJustActed(navigator) before routing or awaiting and passes it to itemMessage, which answers 403 without a request when it is false or when sessionGranted denies the app the item's kind, and otherwise posts a tap only to board/items/<kind>/<id>/do and a start only with via app:<app>; sessionWhere always asks where with the item's kind and id, board_routes.handle passes both to board_items.where, and where answers 404 when either differs from the binding's stored item, which hostBody raises and itemMessage answers as an error without navigating. userJustActed holds only while navigator.userActivation.isActive, and sessionGranted only when the app's sessions grant in the source's app list names the kind. For session/console, sessionMessage, given the same mark by hostMessage, returns without navigating when sessionGranted denies the kind and changes location only when the mark is true.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
  artifact: sha256:7414e031529f85364a2b4506f99c5d0bab7c48dffb6c2127db8a1c4832d5fd7b
  note: propagated from a moved ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "itemMessage" =sha256:c1560897cf506d3dba4092e183882086b0e37aa6ded7bd255648baebf426059e
  artifact: sha256:1368dff500dfd8aecdcdbf209ac21eb559c78719b257b03e37ef978c366042b1
  note: propagated from a moved ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:032ae07f3bebeaf65bea7c60d9ed23bb0ac529e88188790e993329bcc4b0a90f
  artifact: sha256:b0f3cb8b9b9e81f3ff52695458e5d62b317355c3d6875a70cf4decaf7eec79ae
  note: propagated from a moved ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionWhere" =sha256:8a5cdf14601dfaae6e0f1b10d233773f39cf3a85db2667602179f799785155ea
  artifact: sha256:de8a5ccbdda0ea4316e937ccfde13bb97e2c46bb32a827c303631fbd1737df5c
  note: propagated from a moved ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_items.py § "where" =sha256:b90310058bba86e753c940bf96b08d7e5957dae307c47db2dfbc9af21bada475
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_routes.py § "handle" =sha256:f30b79a439b70e38692e322fe4f162802ccdca202a7afa1bf43e8502d73fdebe
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:7414e031529f85364a2b4506f99c5d0bab7c48dffb6c2127db8a1c4832d5fd7b
  note: routeAppMessage changed only in the comment lines its section carries after the function, which now name app_sessions and app_items where they named board_sessions and board_items; the code is unchanged. Moved by the rename of board sessions to app sessions; the assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "itemMessage" =sha256:1368dff500dfd8aecdcdbf209ac21eb559c78719b257b03e37ef978c366042b1
  note: itemMessage now posts a tap to the console's app/items/<kind>/<id>/do and a start to app/session, where it posted to board/items/<kind>/<id>/do and board/session, with the rename of board sessions to app sessions; board/items/{kind}/{id}/do is now only the jobs source's path, to which the console relays. The tap still goes only to the console's own route. The assertion is unaffected but for that path's name.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:b0f3cb8b9b9e81f3ff52695458e5d62b317355c3d6875a70cf4decaf7eec79ae
  note: sessionMessage now posts to the console's app/session and app/session/<binding>/say where it posted to board/session, with the rename of board sessions to app sessions. The assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionWhere" =sha256:de8a5ccbdda0ea4316e937ccfde13bb97e2c46bb32a827c303631fbd1737df5c
  note: sessionWhere now asks the console's app/session/<binding>/where where it asked board/session/<binding>/where, with the rename of board sessions to app sessions. The assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_items.py § "where" =sha256:a9b9323ac5a90ffd414721a62b60a37cc4413ae947afa27fc08e2b08c1327860
  note: board_items.py is renamed app_items.py; where moved with only its refusal wording changed (no such app session for that item). The assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_routes.py § "handle" =sha256:f30b79a439b70e38692e322fe4f162802ccdca202a7afa1bf43e8502d73fdebe
  note: board_routes.py is renamed app_routes.py and its routes are under /api/app/ where they were under /api/board/; handle's dispatch is unchanged. The assertion is unaffected.
- 2026-12-10T14:22:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:7414e031529f85364a2b4506f99c5d0bab7c48dffb6c2127db8a1c4832d5fd7b
  artifact: sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  note: propagated from a moved ground

- 2026-12-10T14:26:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  note: Only a comment in routeAppMessage changed, naming docs/console-app-source.md for an item's session where it named the old contract; no case, check or return changed. The assertion is unaffected.
- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  artifact: sha256:62ad2b6e2bff862ac6628ab54bfe69378eb16870d5dac653729fa6122ec418ec
  note: propagated from a moved ground

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "tapRequest" =sha256:565f6de43a5b3b575e589931837eac87246a12bbbe2cec7b4cdce0e1a0feac72
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "hostMessage" =sha256:d74f8f1aa44512b42dc24076c8af94c4b3b243113bc5dd3130f2fab46305e1ba
  artifact: sha256:649cfa7c740cafa47ac635fb230623f7343cf7d514257981430c467c2ae06568
  note: propagated from a moved ground

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "itemMessage" =sha256:1368dff500dfd8aecdcdbf209ac21eb559c78719b257b03e37ef978c366042b1
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:b0f3cb8b9b9e81f3ff52695458e5d62b317355c3d6875a70cf4decaf7eec79ae
  artifact: sha256:db9f66f43024ef6954be376ba14cf2837d308b0571f6ac20e21a88f9d2cc5c27
  note: propagated from a moved ground

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionWhere" =sha256:de8a5ccbdda0ea4316e937ccfde13bb97e2c46bb32a827c303631fbd1737df5c
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "userJustActed" =sha256:beea282d498fbfb47a712dfa1a4a87b342486bb73fc1129d43944ccb47ada94a
  artifact: sha256:f712822a4668c834fc670be0a81b300a4442b943ee618e4c5488592b331c56e0
  note: propagated from a moved ground

- 2026-12-13T13:20:28-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionGranted" =sha256:7db76db42466e4c4e059e54f6c107297a365449ca51e95cf3fb052c4f69cdd27
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-13T13:40:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_routes.py § "_ROUTES" =sha256:efaacf0e42a1a56945246c4659ae2cba46f1aef39dd3829e8b577a75021ba194
  note: app/tap, the item's do route, the sessions grant for a kind of item and the check that a binding was started for the item named are removed with items; no route the page calls names an item. That start and open still go only from a tap is A0343.

## References
