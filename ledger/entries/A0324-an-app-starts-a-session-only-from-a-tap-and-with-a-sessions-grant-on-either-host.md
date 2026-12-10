---
id: A0324-an-app-starts-a-session-only-from-a-tap-and-with-a-sessions-grant-on-either-host
kind: claim
stated: 2026-12-09T17:35:55-08:00
author: cl-master
grade: argued
supersedes: A0289-an-app-starts-a-session-only-from-a-tap-and-with-a-sessions-grant
verbatim_change: the session machinery moved to bridge.js and now serves app.html's full page as well as the board's full-screen frame; the grant and tap checks are unchanged
verbatim_sha: 7dc996db35235423b0761ac7e99d558b6cde3b32dc5d0709a03d2e122e066124
---

## Assertion

A page hosting an app full screen sends the app's question to a session, and starts the session for it, only when the app holds a sessions grant for that kind of item and a person has just tapped in the page or a frame inside it; a message an app's script sends on its own reaches no session.

## Scope

metric: whether a session/ask message from an app frame reaches the console's start and say routes
cohort: every app's full-screen frame on board.html and its full-page frame on app.html
condition: the tap is read from navigator.userActivation, which a click or key in a descendant frame sets on this page; the console and the jobs source check the grant again on their side

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "userJustActed" =sha256:beea282d498fbfb47a712dfa1a4a87b342486bb73fc1129d43944ccb47ada94a
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionGranted" =sha256:7db76db42466e4c4e059e54f6c107297a365449ca51e95cf3fb052c4f69cdd27
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "sessionMessage" =sha256:49bf67981b8d33bff7ce76b95388b30901af6388daa9114081fa2ffdbc3288dd

## Warrant

sessionMessage reads userJustActed before it awaits anything and returns with an error state, posting nothing to the console, when it is false or when sessionGranted finds no sessions grant naming the item's kind for the sending app in the source's app list; only past both does it call the console's board/session and say routes. userJustActed is true only while navigator.userActivation.isActive.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-09T18:50:23-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0327-an-app-asks-a-session-only-from-a-tap-read-on-arrival · supersedes
  note: The tap mark is now read in hostMessage, which passes it to sessionMessage, so the check that keeps an app's own script from reaching a session no longer lies inside any ground this entry pins, and the Warrant's 'sessionMessage reads userJustActed' no longer describes the code. The successor adds hostMessage to the grounds and restates the Warrant; Assertion, Scope and Backing are unchanged.

## References
