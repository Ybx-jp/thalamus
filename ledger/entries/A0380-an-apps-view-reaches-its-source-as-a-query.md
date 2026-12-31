---
id: A0380-an-apps-view-reaches-its-source-as-a-query
kind: claim
stated: 2026-12-31T13:50:52-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 6e352eaa86d169f4601401455333e3e4af0cdd66185cd2b5f1747735b93cf2b5
---

## Assertion

When app.html opens an app on a view, the app's page has the view as its hash and the app source receives it as the view query of the request for the app's index.html; without a view the address has no query and no hash.

## Scope

metric: where the view an app is opened on is put in its frame's address
cohort: every app frame app.html renders
condition: the view has the shape parseAppHash accepts; a later view the app reports changes app.html's address only, not the frame's

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/bridge.js § "appFrame" =sha256:74f8d8b1a2712409fc2fbd475790f9731955eb9d9ebd4d6c7bd56060fe6a8a8c
- code: packages/thalamus-console/src/thalamus_console/app_source.py § "forward" =sha256:4df4578311fdfad54002fa22e3aa9f253384b554328f9fb32606a6b999e72e8b
- entry: A0328-app-html-sandboxes-its-frame-and-routes-by-window · distinguishes
- entry: A0330-app-html-keeps-an-apps-reported-view-in-its-address · distinguishes

## Warrant

appFrame appends ?view= with the encoded view and then # with the view to the index.html address, or nothing when there is no view; a browser sends the query and never the fragment, and forward puts the query it is given on the source's address when it has the forwarder's shape, which an encoded view does. A0328 is about the frame's sandbox and A0330 about the view an app reports back.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console-apps.md · standing · cites-as-live
