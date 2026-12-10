---
id: A0329-an-app-frame-opens-only-an-https-link-through-its-host
kind: claim
stated: 2026-12-10T00:11:16-08:00
author: cl-master
grade: argued
supersedes: A0323-an-app-frame-reaches-a-run-or-an-https-link-only-through-its-host
verbatim_change: app/run and app/open are removed with the board, so a frame can no longer ask its page to go to a job run or to open a view; the https rule for app/link is unchanged
verbatim_sha: 187b91e37ced426d1d063b421c4a478f96f8a735a3b105ffdd106aa236851600
---

## Assertion

An app frame can make its page open a link only with app/link naming an https URL, which the page opens in a new tab with no opener and no referrer; an app/link naming any other URL is dropped.

## Scope

metric: what an app frame can make its hosting page open in a new tab
cohort: every app frame app.html renders
condition: the frame's own sandbox, which allows no navigation or popup of its own, is A0328's; app/navigate is A0330's and app/call A0321's

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "httpsUrl" =sha256:f89c4ac5bac57f407584adc5f68ed6a6e1f9716426707d55a5540623c45090eb
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "hostMessage" =sha256:d74f8f1aa44512b42dc24076c8af94c4b3b243113bc5dd3130f2fab46305e1ba

## Warrant

routeAppMessage returns a link act only for a URL httpsUrl accepts and drops the message otherwise; httpsUrl parses the value and returns it only when its protocol is https:; hostMessage opens a link act with window.open(url, "_blank", "noopener,noreferrer").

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

- 2026-12-10T14:26:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:59125ba1514101d74ae9aff04583059965a41ae953682f4711fb0d629463262f
  note: Only a comment in routeAppMessage changed, naming docs/console-app-source.md for an item's session where it named the old contract; no case, check or return changed. The assertion is unaffected.

## References
- docs/console-app-source.md · standing · cites-as-live
