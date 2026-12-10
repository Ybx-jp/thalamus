---
id: A0326-app-taps-go-only-from-a-tap
kind: claim
stated: 2026-12-09T18:46:33-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 0dc2e4295d4e9e6e3ee6c4ba2f0154aa15768ec7cfb3a20229ecdedd4c9aee01
---

## Assertion

An app frame's app/tap, session/start and session/open reach the console only from a full page (the board's full-screen frame or app.html's), only when the app holds the sessions grant for the item's kind, and only when the console page carried a user activation as the message arrived; a tap is sent only to the console's own board/items/<kind>/<id>/do; session/open sends the console to a binding's session only when the console says that binding was started for the item named; session/console likewise sends the console page to the item's session only when that activation is present.

## Scope

metric: whether a frame's app/tap, session/start or session/open message causes the host page to request anything of the console, and whether a session/console message sends the console page anywhere
cohort: every app frame registered on board.html or app.html
condition: activation is navigator.userActivation.isActive on the console page; the console and the source check the item, scope and grant again; that the console records a tap before relaying it to the source is A0319's

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "tapRequest" =sha256:565f6de43a5b3b575e589931837eac87246a12bbbe2cec7b4cdce0e1a0feac72
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "hostMessage" =sha256:d74f8f1aa44512b42dc24076c8af94c4b3b243113bc5dd3130f2fab46305e1ba
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "itemMessage" =sha256:c1560897cf506d3dba4092e183882086b0e37aa6ded7bd255648baebf426059e
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:032ae07f3bebeaf65bea7c60d9ed23bb0ac529e88188790e993329bcc4b0a90f
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionWhere" =sha256:8a5cdf14601dfaae6e0f1b10d233773f39cf3a85db2667602179f799785155ea
- code: packages/thalamus-console/src/thalamus_console/board_items.py § "where" =sha256:b90310058bba86e753c940bf96b08d7e5957dae307c47db2dfbc9af21bada475
- code: packages/thalamus-console/src/thalamus_console/board_routes.py § "handle" =sha256:4b444b057bd23e8ccca02924377092295961667e69dc67c29d94bc55cbcc2f30
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "fullPage" =sha256:b9c753ad359ce602425dec209bd9429a077658e5d6c2ecef0262d11613613a4c
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "userJustActed" =sha256:beea282d498fbfb47a712dfa1a4a87b342486bb73fc1129d43944ccb47ada94a
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionGranted" =sha256:7db76db42466e4c4e059e54f6c107297a365449ca51e95cf3fb052c4f69cdd27

## Warrant

routeAppMessage returns tap, session-start and session-open only when fullPage(entry) holds and the message has an id, with tapRequest checking the item, action, scope and text shapes; hostMessage reads userJustActed(navigator) before routing or awaiting and passes it to itemMessage, which answers 403 without a request when it is false or when sessionGranted denies the app the item's kind, and otherwise posts a tap only to board/items/<kind>/<id>/do and a start only with via app:<app>; sessionWhere always asks where with the item's kind and id, board_routes.handle passes both to board_items.where, and where answers 404 when either differs from the binding's stored item, which hostBody raises and itemMessage answers as an error without navigating. fullPage holds only for a frame in full or page mode, userJustActed only while navigator.userActivation.isActive, and sessionGranted only when the app's sessions grant in the source's app list names the kind. For session/console, routeAppMessage returns session-console only when fullPage(entry) holds, and sessionMessage, given the same mark by hostMessage, returns without navigating when sessionGranted denies the kind and changes location only when the mark is true.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  artifact: sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
  note: propagated from a moved ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_routes.py § "handle" =sha256:4b444b057bd23e8ccca02924377092295961667e69dc67c29d94bc55cbcc2f30
  artifact: sha256:f30b79a439b70e38692e322fe4f162802ccdca202a7afa1bf43e8502d73fdebe
  note: propagated from a moved ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "fullPage" =sha256:b9c753ad359ce602425dec209bd9429a077658e5d6c2ecef0262d11613613a4c
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-10T00:20:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0331-app-taps-go-only-from-a-tap-under-the-grant · supersedes
  note: the full-page clause and its fullPage ground are gone with the board's tiles; the grant, the activation, the tap's route and the binding check are unchanged.

## References
