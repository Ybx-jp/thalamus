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

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:dd0ca6a731c02bc5186b1c1ad817ee7666d4ac918d1fa1d1653a5cdd988a5ded
  artifact: sha256:9e9bb6f0ae5868e6a5ffff2a37a3c3e4aab4bc04a72c7b88b1818f601dc4c2cb
  note: propagated from a moved ground
- 2026-12-10T00:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:d8f92e3494e3d87942421ae3dc98bae95becaf1662b7ff0ab331331cf0e39ccb
  note: appFrame and registerFrame lost their mode and widget arguments, and the run hook went with the jobs page; the refusal now says which of the two happened, an unreachable source (with the reason ensureAppList recorded in appListError) or an app the source does not list, still one line through noApp with its link back; parsing the hash, refusing an app the source does not list and replacing main with the single frame are unchanged. The assertion is unaffected.
- 2026-12-10T14:22:04-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:d8f92e3494e3d87942421ae3dc98bae95becaf1662b7ff0ab331331cf0e39ccb
  artifact: sha256:07184b5802e31b9ef61b64fd51328be1244f17d23bc68600f0c0aebf4913278d
  note: propagated from a moved ground

- 2026-12-10T14:26:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:07184b5802e31b9ef61b64fd51328be1244f17d23bc68600f0c0aebf4913278d
  note: Only the page's two refusal lines changed, saying the app source where they said the jobs source; the checks and what the page draws are unchanged. The assertion is unaffected.
- 2026-12-31T13:50:27-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/apppage.js § "bootAppPage" =sha256:07184b5802e31b9ef61b64fd51328be1244f17d23bc68600f0c0aebf4913278d
  artifact: sha256:71955e975333b4dcbd161bef1a384c082722e450f15a2ca38531dab42955216c
  note: propagated from a moved ground

- 2026-12-31T13:51:42-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0378-an-app-page-opens-its-frame-beside-the-list-and-removes-an-unlisted-app · supersedes
  note: The page opens the app's frame before the source's list has answered and removes it when the list does not name the app, so showing only an app it has checked no longer holds, and an unreachable source is retried rather than refused. The header words are unchanged.

## References
