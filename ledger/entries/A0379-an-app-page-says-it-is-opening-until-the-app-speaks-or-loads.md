---
id: A0379-an-app-page-says-it-is-opening-until-the-app-speaks-or-loads
kind: claim
stated: 2026-12-31T13:50:52-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: d553e219d73c729aa403ea93e11be78eac64274be61bb232e8b4dca0f64f3a9f
---

## Assertion

app.html shows that the app is opening, with a link back to the roster, over the frame until the app sends a message or its page has loaded with the source's list answered; while the source leaves the list unanswered it says why and asks again every two seconds, and once it answers it opens the frame again unless the app has already sent a message.

## Scope

metric: what covers the frame on app.html, and when it goes
cohort: every address app.html is opened at that names an app
condition: after four seconds the words become that it is still connecting; a frame load before the list has answered does not lift the cover, since a browser also fires it for its own error page; an app that has sent a message stays uncovered while the list is retried; an error reply to the list counts as no answer

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:71955e975333b4dcbd161bef1a384c082722e450f15a2ca38531dab42955216c
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "waitCover" =sha256:8bdd00a118a05d3d92f5c61ccb3c58c4d1662de4ddc2353a4cd7085aa7356ae3
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "LIST_RETRY_MS" =sha256:99f073eaac076d9db01b6bc62d7593007c3ae2bf0f7929dce805206e54748421
- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "ensureAppList" =sha256:2cf8e4c330a23fa5c8c724e4a19cf31ba39352a9e681dbc9e9fb21b790e72480
- entry: A0378-an-app-page-opens-its-frame-beside-the-list-and-removes-an-unlisted-app · distinguishes

## Warrant

The cover, its opening words and its link are markup in app.html, drawn before any script. waitCover changes the words after SLOW_MS and hides the cover on off(). bootAppPage calls off() on a message from the frame's own window, on the frame's load once the list has named the app, and after the list when the frame had loaded already. ensureAppList keeps a list only when one came and otherwise records the reason in appListError, on which bootAppPage says the reason, waits LIST_RETRY_MS and asks again; after such a failure it sets the frame's src anew unless the app has spoken. A0378 is about which app's frame the page keeps, not what covers it.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console-apps.md · standing · cites-as-live
