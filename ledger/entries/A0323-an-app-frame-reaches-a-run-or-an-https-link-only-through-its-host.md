---
id: A0323-an-app-frame-reaches-a-run-or-an-https-link-only-through-its-host
kind: claim
stated: 2026-12-09T17:35:55-08:00
author: cl-master
grade: argued
supersedes: A0272-an-app-frame-reaches-a-run-or-an-https-link-only-through-the-board
verbatim_change: the routing and the https check moved to bridge.js and now serve app.html's full page as well as the board; what a frame may make its page navigate to or open is unchanged
verbatim_sha: 40a15b13f3a2963a68324f4b70304a285c2dd67cd00e4ec904a36cef2c4433f5
---

## Assertion

An app frame can ask its hosting page to go to a job run's page only by naming a run id the jobs source's runs route would take, and to open a link only when it is https; an open may name a view token, matched whole, that becomes the full page's hash; anything else in those messages is dropped.

## Scope

metric: what an app frame can make its hosting page navigate to or open
cohort: every app frame board.html or app.html renders, tile, full screen or full page
condition: the frame's own sandbox, which allows no navigation of its own, is A0322's; a full page's app/navigate is A0320's and its app/call A0321's

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b367301df43d4f8f41334db94d5101e3653f9e1fd539f382062f29827c184b44
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "httpsUrl" =sha256:f89c4ac5bac57f407584adc5f68ed6a6e1f9716426707d55a5540623c45090eb

## Warrant

routeAppMessage returns a run act only when the run matches the hex run-id pattern whole, an open's view only when it matches the token pattern whole, and a link act only for a URL httpsUrl accepts; httpsUrl parses the value and returns it only when its protocol is https:.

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
  note: The only change is the app/call case answering an out-of-shape call; the app/run, app/link and app/open cases are unchanged. The assertion is unaffected.
- 2026-12-09T18:47:00-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b8f6846cdcb8dbf4c4a0e9f71baf16b05acf9c501effe8250b5be5e9cb47e15b
  artifact: sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  note: propagated from a moved ground
- 2026-12-09T18:47:09-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  note: routeAppMessage gains the app/tap, app/scopes, session/start and session/open cases, each returning null unless fullPage(entry) holds and the message has an id; no existing case changed. The app/run, app/link and app/open cases are unchanged.
- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:8824c8e3a25824bb6e8024eeab91c129389cf8a5b9706b17c6df5f2465449a6d
  artifact: sha256:49e3c69bc25d8b5982445027c3d1233220310533a4942565fdb63d8ead45f503
  note: propagated from a moved ground
- 2026-12-10T00:20:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0329-an-app-frame-opens-only-an-https-link-through-its-host · supersedes
  note: app/run and app/open are removed, so the successor claims only the https rule for app/link, which is unchanged.

## References
