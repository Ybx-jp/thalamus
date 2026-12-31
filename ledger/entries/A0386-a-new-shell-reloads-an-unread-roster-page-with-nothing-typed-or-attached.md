---
id: A0386-a-new-shell-reloads-an-unread-roster-page-with-nothing-typed-or-attached
kind: claim
stated: 2026-12-31T13:55:45-08:00
author: cl-master
grade: argued
supersedes: A0383-a-new-shell-reloads-the-page-only-unread-and-with-nothing-typed
verbatim_change: an attachment waiting in the tray now stops the reload, where it was not looked at, and a page out of sight reloads only when it is not showing a session; the five seconds, the text boxes, the retry and the once-a-minute ask are unchanged
verbatim_sha: 5a7e6dd660dd3b3de59224a034ca02b89f2c3c53d9a2d489d85d6a42e4c01270
---

## Assertion

When a new service worker takes over an open roster page, the page reloads onto the new files only within five seconds of opening, or while it is out of sight and not showing a session, and in either case only while its text boxes are empty and no attachment waits in the composer's tray; otherwise it waits, and tries again whenever the page is shown or hidden.

## Scope

metric: when the roster page reloads by itself for a new shell
cohort: every takeover by a new service worker of a page that runs app.js and already had one
condition: text boxes are textareas and text or search inputs; an attachment counts from the moment it is in the tray, uploaded or not; a file still being chosen is protected only by the session view being out of sight, so not in the first five seconds; coming back to the page asks for a new worker at most once a minute; app.html does not run app.js and takes the new files at its next opening

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/app.js § "mayReload" =sha256:007932303ecd05b68d60bc7544d4d4f94dd91b2606009ebee43cdc8ec7cf8f3c
- js: packages/thalamus-console/src/thalamus_console/static/media.js § "renderTray" =sha256:3da68fecfcdeddbc46af9c5ebc384e562d4839267d3ccc8daeb645064a991b9d
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "pollLoop" =sha256:8b1965abaf68e1261861787aba9cfcf4e1e93520ac9e24a10d8ff31b76841150
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "JUST_OPENED_MS" =sha256:aa5391cd57d4040b2dccbb14c7e2960dd492c5940bb1669935b5a290e98a9cbd
- js: packages/thalamus-console/src/thalamus_console/static/app.js § "SHELL_CHECK_MS" =sha256:f91db6c5bd6ac609ba337792fa90a9e20cee2161011dd27b455b484a2972d496

## Warrant

The registration code follows pollLoop at the top level and so sits in its section. controllerchange marks a new shell when a worker was in control before, and takeShell reloads only when mayReload allows it; visibilitychange, which fires on hiding and on showing, calls takeShell again, and calls the registration's update when SHELL_CHECK_MS has passed since the last ask. mayReload is false when any of the boxes it selects holds more than spaces or the tray element is shown, which renderTray does exactly when the tray holds something; otherwise it is true when the page was opened less than JUST_OPENED_MS ago, or when the document is hidden and the body's view is not session. A session view is left out because the phone's file picker can be what hides the page.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/static/app.js · standing · cites-as-live
- src/thalamus/harness/skills/ship-a-browser-surface/SKILL.md · standing · cites-as-live
