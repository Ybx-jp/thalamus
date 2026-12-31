---
id: A0383-a-new-shell-reloads-the-page-only-unread-and-with-nothing-typed
kind: claim
stated: 2026-12-31T13:50:53-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 4b79e4406acc49cd39beb5cd0ca613f0cf705c02b9eb021e81eba30e7e65f173
---

## Assertion

When a new service worker takes over an open roster page, the page reloads onto the new files only within five seconds of opening or while it is out of sight, and only while its text boxes are empty; otherwise it waits, and tries again whenever the page is shown or hidden.

## Scope

metric: when the roster page reloads by itself for a new shell
cohort: every takeover by a new service worker of a page that runs app.js and already had one
condition: text boxes are textareas and text or search inputs; attachments waiting in the composer's tray are not looked at; coming back to the page asks for a new worker at most once a minute; app.html does not run app.js and takes the new files at its next opening

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/app.js § "mayReload" =sha256:dc36eb5f669625472abb4a8e597912bef2090d2ddb16cccf6d15e952e6ec3fe2
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "pollLoop" =sha256:8b1965abaf68e1261861787aba9cfcf4e1e93520ac9e24a10d8ff31b76841150
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "JUST_OPENED_MS" =sha256:aa5391cd57d4040b2dccbb14c7e2960dd492c5940bb1669935b5a290e98a9cbd
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "SHELL_CHECK_MS" =sha256:f91db6c5bd6ac609ba337792fa90a9e20cee2161011dd27b455b484a2972d496

## Warrant

The registration code follows pollLoop at the top level and so sits in its section. controllerchange marks a new shell when a worker was in control before, and takeShell reloads only when mayReload allows it; visibilitychange, which fires on hiding and on showing, calls takeShell again, and calls the registration's update when SHELL_CHECK_MS has passed since the last ask. mayReload is false when any of the boxes it selects holds more than spaces, and otherwise true only when the document is hidden or was opened less than JUST_OPENED_MS ago.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-31T13:55:45-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/app.js § "mayReload" =sha256:dc36eb5f669625472abb4a8e597912bef2090d2ddb16cccf6d15e952e6ec3fe2
  artifact: sha256:f7632a79678d4f93cc06d9d5cd260765d5b7d3c0f2799145c0ad44f8d7524a0c
  note: propagated from a moved ground

- 2026-12-31T13:56:18-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0386-a-new-shell-reloads-an-unread-roster-page-with-nothing-typed-or-attached · supersedes
  note: mayReload now also refuses while an attachment waits in the tray, and a page out of sight reloads only when it is not showing a session, so being hidden with empty text boxes is no longer enough. The five seconds, the retry on showing and hiding, and the once-a-minute ask are unchanged.

## References
