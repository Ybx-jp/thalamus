---
id: A0264-an-app-widget-frame-is-sandboxed-and-routed-by-its-window
kind: claim
stated: 2026-11-23T23:25:31-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: d5199dabd49fce18a3d475946b7ce4d536ba36ea93eaaa16f6dc23c6cdafa823
---

## Assertion

The board embeds an app widget in an iframe whose sandbox allows scripts and nothing else, so the app runs in an opaque origin, and the board acts on a message only when it comes from one of its own registered app frames, finding the app by the sending window and never by anything the message says.

## Scope

metric: what an app frame is allowed by its sandbox, and how the board decides which app a message speaks for
cohort: every app widget the board page renders, as a tile or full screen
condition: the frame-src policy that keeps a registered frame from navigating to another origin lives in board.html and is measured there; the server-side grant is the jobs source's

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/board.js § "appFrame" =sha256:3e1c2e05e245150ed63f4420cb601c95a368417cb18180fea43d6d788b3b1526
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:647744831c5c564153ba355eeeebf727e40c1986f961abe4c48d5447ec6161dc

## Warrant

appFrame sets sandbox to allow-scripts alone, which leaves out allow-same-origin and so gives the frame an opaque origin; routeAppMessage looks the sender up in the registry keyed by contentWindow and returns null for any window it does not hold, and the app it acts for is the registry entry's, not a field of the message.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-11-25T21:55:50-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "appFrame" =sha256:3e1c2e05e245150ed63f4420cb601c95a368417cb18180fea43d6d788b3b1526
  artifact: sha256:3f752f9e5b05d772e9f1bac8ab923381af02e91d6f4f79789f96688206d5e932
  note: propagated from a moved ground

- 2026-11-25T21:55:50-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:647744831c5c564153ba355eeeebf727e40c1986f961abe4c48d5447ec6161dc
  artifact: sha256:4aa0647281bec88703ae7a54eb49398b7e5b720e72d83fbda606c9d04cdf8981
  note: propagated from a moved ground

- 2026-11-25T22:55:00-08:00 · corroborated · grade: argued · author: main
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "appFrame" =sha256:3f752f9e5b05d772e9f1bac8ab923381af02e91d6f4f79789f96688206d5e932
  note: appFrame now takes a view for the full page's hash, and the view reaching it is matched whole against [A-Za-z0-9._-]{1,64}; the sandbox is still allow-scripts alone

- 2026-11-25T22:55:00-08:00 · corroborated · grade: argued · author: main
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:4aa0647281bec88703ae7a54eb49398b7e5b720e72d83fbda606c9d04cdf8981
  note: routeAppMessage gained app/run, app/link and open's view and sheet; it still returns null when the sending window is not in the registry, and every act it returns carries the registry entry, not a field of the message
- 2026-12-01T18:18:58-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:4aa0647281bec88703ae7a54eb49398b7e5b720e72d83fbda606c9d04cdf8981
  artifact: sha256:f84d9de64545a32ea86ca81682a3c9c0de875eb6ade0b743bf087dabf27c5e86
  note: propagated from a moved ground

- 2026-12-01T19:30:00-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:f84d9de64545a32ea86ca81682a3c9c0de875eb6ade0b743bf087dabf27c5e86
  note: routeAppMessage gained the session/watch, session/unwatch, session/console and session/ask cases; each returns null unless the sending window is a registered full-screen frame, and every act it returns carries the registry entry, so the app is still identified by the frame and never by a field of the message. The item and text in the message are payload, checked for shape and for the app's sessions grant; they do not name an app.
- 2026-12-07T13:36:09-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:f84d9de64545a32ea86ca81682a3c9c0de875eb6ade0b743bf087dabf27c5e86
  artifact: sha256:73fa8bc4f41225bf8eb88bcea84841febf6f0ffafacef9b9c4f7bf154196cddf
  note: propagated from a moved ground

- 2026-12-07T13:36:18-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:73fa8bc4f41225bf8eb88bcea84841febf6f0ffafacef9b9c4f7bf154196cddf
  note: the section's span picked up the rewritten plain comment above `const SESSION_KIND`, which replaced the per-kind table that followed routeAppMessage; routeAppMessage itself and the frame routing are unchanged
- 2026-12-09T17:33:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "appFrame" =sha256:3f752f9e5b05d772e9f1bac8ab923381af02e91d6f4f79789f96688206d5e932
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-09T17:33:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "routeAppMessage" =sha256:73fa8bc4f41225bf8eb88bcea84841febf6f0ffafacef9b9c4f7bf154196cddf
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-09T17:33:13-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appFrame" =sha256:6e72694e6ca6aa50ad2660022881da3e596912138d04b904f6206336a7b2fe77
  note: appFrame moved from board.js to bridge.js, the app host board.html now loads before board.js; it builds the frame with setAttribute instead of h() and still sets sandbox to allow-scripts alone. The assertion is unaffected.
- 2026-12-09T17:33:13-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b367301df43d4f8f41334db94d5101e3653f9e1fd539f382062f29827c184b44
  note: routeAppMessage moved to bridge.js; board.js's message listener hands every event to hostMessage, which calls routeAppMessage(apps, ev.source, ev.data) and still finds the app by the sending window only. New cases (app/call, app/navigate) take the app from the same registry entry. The assertion is unaffected.
- 2026-12-09T17:45:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0322-an-app-frame-is-sandboxed-and-routed-by-its-window-on-either-host · supersedes
  note: appFrame and routeAppMessage moved to bridge.js, where they also serve app.html's full page; a corroboration naming bridge.js is not a reading of a board.js ground, so freshness would watch neither new span. The successor pins them where they are and widens the cohort to both host pages. The sandbox and the routing are unchanged.

## References
