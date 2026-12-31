---
id: A0378-an-app-page-opens-its-frame-beside-the-list-and-removes-an-unlisted-app
kind: claim
stated: 2026-12-31T13:50:52-08:00
author: cl-master
grade: argued
supersedes: A0320-an-app-opens-full-page-from-a-header-word
verbatim_change: the page no longer checks the source's list before it opens the frame: the frame opens beside the list and is removed when the list does not name the app, and an unreachable source is asked again instead of refused; the header words are unchanged
verbatim_sha: b8006c5e132bedc185cc09a8c34a78dca72db349347bb07420fae7edd4de4064
---

## Assertion

Each app the app source lists with nav true becomes a word in the console header, at most three, linking to app.html with the app id in the hash; that page opens the app's frame at once and reads the source's list beside it, and when the list does not name the app it removes the frame, stops acting on its messages and says so with a link back.

## Scope

metric: which apps appear in the roster header, and which app's frame app.html keeps on screen
cohort: every app in the app source's GET apps list, and every address app.html is opened at
condition: an app id outside the console's id shape is skipped in the header and refused by the page with no frame; until the list answers, a frame the list will not name is registered and its messages are acted on, so what the source answers for an app it does not list is the source's to refuse; a source that gives no list leaves the frame in place, under the cover A0379 describes

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/app.js § "navApps" =sha256:4f2928563182b099e6199cd9652630e3b99c74ae693d520df8c416c09317505a
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:71955e975333b4dcbd161bef1a384c082722e450f15a2ca38531dab42955216c
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "noApp" =sha256:2f552114e433a374dc85403723c78942171b50001f201a6e87b09e1c1be23a94
- entry: A0330-app-html-keeps-an-apps-reported-view-in-its-address · distinguishes

## Warrant

navApps keeps only list entries whose nav is literally true and whose id matches the id shape, stops at NAV_APPS_MAX (3), and links each to app.html#<id>. bootAppPage parses the hash, and for an address that names an app puts the frame appFrame builds in the page's main element and registers it before it awaits ensureAppList. When the list answers without that app it deletes the frame's window from the registry routeAppMessage reads, and noApp replaces main, and the frame with it, by one line and a link to the roster. A0330 is about where the page keeps a view the app reports, not which app it shows.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
