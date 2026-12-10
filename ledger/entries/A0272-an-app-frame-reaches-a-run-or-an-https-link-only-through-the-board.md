---
id: A0272-an-app-frame-reaches-a-run-or-an-https-link-only-through-the-board
kind: claim
stated: 2026-11-25T21:56:08-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 9ffebe81117dd121f2bf03ef105d89cdb393913797781926283679cc2e648ac7
---

## Assertion

An app frame can ask the board to go to a job run's page only by naming a run id the jobs source's runs route would take, and to open a link only when it is https; an open may name a view token, matched whole, that becomes the full page's hash; anything else in those messages is dropped.

## Scope

metric: what an app frame can make the board navigate to or open
cohort: every app widget the board renders, tile or full screen
condition: the frame's own sandbox, which allows no navigation of its own, is A0264's

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:4aa0647281bec88703ae7a54eb49398b7e5b720e72d83fbda606c9d04cdf8981
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "httpsUrl" =sha256:c660e53f5c029165bb93932cc69a4c7a37c631938aa12511e78700133e6cf5db

## Warrant

routeAppMessage returns a run act only when the run matches the hex run-id pattern whole, an open's view only when it matches the token pattern whole, and a link act only for a URL httpsUrl accepts; httpsUrl parses the value and returns it only when its protocol is https:.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-01T18:18:58-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:4aa0647281bec88703ae7a54eb49398b7e5b720e72d83fbda606c9d04cdf8981
  artifact: sha256:f84d9de64545a32ea86ca81682a3c9c0de875eb6ade0b743bf087dabf27c5e86
  note: propagated from a moved ground

- 2026-12-01T19:30:00-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:f84d9de64545a32ea86ca81682a3c9c0de875eb6ade0b743bf087dabf27c5e86
  note: The session/* cases were added beside app/open, app/run and app/link; those three are unchanged: open still comes only from a tile with a token view, run is a 4-32 hex id, link must be https.
- 2026-12-01T23:40:29-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "httpsUrl" =sha256:c660e53f5c029165bb93932cc69a4c7a37c631938aa12511e78700133e6cf5db
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-01T23:40:35-08:00 · corroborated · grade: argued · author: main
  evidence: js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "httpsUrl" =sha256:e68a1cbd960eb28773a4ea23f82ab056bd14d85f4286d40304c2f8eff69fcf78
  note: httpsUrl moved verbatim from board.js to dispatch.js, which the board loads before board.js and the jobs pages share; routeAppMessage in board.js still calls it, so the assertion is unaffected.
- 2026-12-07T13:36:09-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:f84d9de64545a32ea86ca81682a3c9c0de875eb6ade0b743bf087dabf27c5e86
  artifact: sha256:73fa8bc4f41225bf8eb88bcea84841febf6f0ffafacef9b9c4f7bf154196cddf
  note: propagated from a moved ground

- 2026-12-07T13:36:18-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:73fa8bc4f41225bf8eb88bcea84841febf6f0ffafacef9b9c4f7bf154196cddf
  note: the section's span picked up the rewritten plain comment above `const SESSION_KIND`, which replaced the per-kind table that followed routeAppMessage; the run and link routing is unchanged
- 2026-12-09T17:33:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:73fa8bc4f41225bf8eb88bcea84841febf6f0ffafacef9b9c4f7bf154196cddf
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-09T17:33:13-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b367301df43d4f8f41334db94d5101e3653f9e1fd539f382062f29827c184b44
  note: routeAppMessage and httpsUrl moved to bridge.js; the app/run, app/link and app/open cases are unchanged, and the board still acts on them through hostMessage's hooks. The assertion is unaffected.
- 2026-12-09T17:45:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0323-an-app-frame-reaches-a-run-or-an-https-link-only-through-its-host · supersedes
  note: routeAppMessage and httpsUrl moved to bridge.js and serve app.html too; the successor pins both where they are now, since a corroboration in another file leaves the ground unwatched. The run, link and open filters are unchanged.

## References
