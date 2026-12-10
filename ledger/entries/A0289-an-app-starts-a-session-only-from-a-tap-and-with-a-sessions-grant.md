---
id: A0289-an-app-starts-a-session-only-from-a-tap-and-with-a-sessions-grant
kind: claim
stated: 2026-12-01T17:48:39-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 668e9c40a65c919c507e62c83c3260ab658aa005def6bd31ef8205c91ce54bb3
---

## Assertion

The board sends an app's question to a session, and starts the session for it, only when the app holds a sessions grant for that kind of item and a person has just tapped in the page or a frame inside it; a message an app's script sends on its own reaches no session.

## Scope

metric: whether a session/ask message from an app frame reaches the console's start and say routes
cohort: every app widget's full-screen frame on the board page
condition: the tap is read from navigator.userActivation, which a click or key in a descendant frame sets on this page; the console and the jobs source check the grant again on their side

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/board.js § "userJustActed" =sha256:beea282d498fbfb47a712dfa1a4a87b342486bb73fc1129d43944ccb47ada94a
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "sessionGranted" =sha256:7db76db42466e4c4e059e54f6c107297a365449ca51e95cf3fb052c4f69cdd27
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "sessionMessage" =sha256:6c90682094b9531f307dd89f9ea2dce2093ff3332bed68b102b11f13ea99bbef

## Warrant

sessionMessage reads userJustActed before it awaits anything and returns with an error state, posting nothing to the console, when it is false or when sessionGranted finds no sessions grant naming the item's kind for the sending app; only past both does it call the console's board/session and say routes. userJustActed is true only while navigator.userActivation.isActive.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-01T23:40:29-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "userJustActed" =sha256:beea282d498fbfb47a712dfa1a4a87b342486bb73fc1129d43944ccb47ada94a
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-01T23:40:35-08:00 · corroborated · grade: argued · author: main
  evidence: js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "userJustActed" =sha256:beea282d498fbfb47a712dfa1a4a87b342486bb73fc1129d43944ccb47ada94a
  note: userJustActed moved verbatim from board.js to dispatch.js, which the board loads before board.js; sessionMessage in board.js still reads it before awaiting anything, so the assertion is unaffected.
- 2026-12-09T17:33:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "sessionGranted" =sha256:7db76db42466e4c4e059e54f6c107297a365449ca51e95cf3fb052c4f69cdd27
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-09T17:33:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "sessionMessage" =sha256:6c90682094b9531f307dd89f9ea2dce2093ff3332bed68b102b11f13ea99bbef
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-09T17:33:13-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:49bf67981b8d33bff7ce76b95388b30901af6388daa9114081fa2ffdbc3288dd
  note: sessionGranted and sessionMessage moved to bridge.js. sessionMessage still reads userJustActed before awaiting anything and checks sessionGranted against the app list (now ensureAppList, the same GET apps) before calling the console's board/session and say routes, through hostPost instead of consolePost. The assertion is unaffected; the same function now also serves app.html's full-page frame.
- 2026-12-09T17:45:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0324-an-app-starts-a-session-only-from-a-tap-and-with-a-sessions-grant-on-either-host · supersedes
  note: userJustActed, sessionGranted and sessionMessage moved to bridge.js (userJustActed by way of dispatch.js and cards.js, unwatched since the first move) and serve app.html's full page too; the successor pins all three where they are now. The grant and tap checks are unchanged.

## References
