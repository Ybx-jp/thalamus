---
id: A0320-an-app-opens-full-page-from-a-header-word
kind: claim
stated: 2026-12-09T17:32:19-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 8fc0e8f5c7e6d0e476781a0bcfc219dd56942d639f1abc468f61e8a447e42357
---

## Assertion

Each app the jobs source lists with nav true becomes a word in the console header, at most three, linking to app.html with the app id in the hash; that page shows only the app's frame, after checking the source lists that app.

## Scope

metric: which apps appear in the roster header and what app.html draws
cohort: every app in the jobs source's GET apps list
condition: an app id outside the console's id shape is skipped; an unlisted or unreachable app gets the page's own one-line refusal and a link back

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/app.js § "navApps" =sha256:4f2928563182b099e6199cd9652630e3b99c74ae693d520df8c416c09317505a
- js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:dd0ca6a731c02bc5186b1c1ad817ee7666d4ac918d1fa1d1653a5cdd988a5ded

## Warrant

navApps keeps only list entries whose nav is literally true and whose id matches the id shape, stops at NAV_APPS_MAX (3), and links each to app.html#<id>; bootAppPage parses the hash, refuses an app the source's list does not name, and otherwise replaces the page's main element with the single frame appFrame builds.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console.md · standing · cites-as-live
