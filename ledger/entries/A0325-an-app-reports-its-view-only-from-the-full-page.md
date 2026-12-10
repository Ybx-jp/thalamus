---
id: A0325-an-app-reports-its-view-only-from-the-full-page
kind: claim
stated: 2026-12-09T17:39:27-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 1b90ff2240bb4ab3b9b5c20c7a08b83d6b04df9693a044506ec98849aa92aab9
---

## Assertion

Only a frame app.html hosts may send app/navigate, with a view of the app path's shape, and app.html keeps that view in its address hash after the app id, so a reload or a shared address opens the app on it.

## Scope

metric: which frames may report a view and where the reported view goes
cohort: every app frame registered on board.html or app.html
condition: the page replaces its history entry rather than adding one, so back leaves the app

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "routeAppMessage" =sha256:b367301df43d4f8f41334db94d5101e3653f9e1fd539f382062f29827c184b44
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:dd0ca6a731c02bc5186b1c1ad817ee7666d4ac918d1fa1d1653a5cdd988a5ded
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "parseAppHash" =sha256:a466d7de3173f311ccbb54ef18a7447789705d0c3e7ecab04fbd2365b7ebc0b2

## Warrant

routeAppMessage answers app/navigate only for a registry entry whose mode is page, which only bootAppPage registers, and only when the view matches APP_VIEW; bootAppPage's navigate hook writes appHash(app, view) with history.replaceState, and on load parseAppHash reads the same shape back and appFrame passes the view to the frame's own hash.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console.md · standing · cites-as-live
- docs/console-jobs-source.md · standing · cites-as-live
