---
id: A0317-job-branch-widget-lists-the-listing-and-pushes-only-what-the-source-marks
kind: claim
stated: 2026-12-07T22:05:36-08:00
author: cl-master
grade: argued
supersedes: A0293-job-branch-widget-lists-every-unmerged-branch
verbatim_change: the console holds no job-branch dispatches, so the widget draws the landing listing's branches alone rather than appending the dispatches it ranked; the pushes and the empty line are unchanged
verbatim_sha: 1938cd48375c971c372b602de042a5f28ac71e8a1c4a7524780e4d61954f5cb1
---

## Assertion

The board's job-branch widget draws a row for every branch in the jobs source's landing listing, in the listing's order, and no other row; a row offers Send to its owner only for a branch in conflict that the source marks sendable and that names an owner, Try merging now on the board only for a mergeable branch that needs the operator, and with no branch in the listing the widget prints the all-in-main line, the listing's total of job branches and its check time instead of nothing.

## Scope

metric: which rows and pushes the board's job-branch widget draws for a landing listing
cohort: the board page's job-branch widget
condition: the order (needs you first, then oldest), needs_you, can_send and can_merge are the jobs source's (LandingList in jobs_source.openapi.json); a source that answers 404 for the listing gets no widget (board.js loadLanding)

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/cards.js § "landingWidget" =sha256:c8351a87d93303acd6872c030fbcb95ebb4937de3de16ef528c0a31339c446a6
- js: packages/thalamus-console/src/thalamus_console/static/cards.js § "landingWords" =sha256:8bc8b747c7956cef7d7dc5a706ea00a57cb4f41f3e7a57da8e84599867c88ad1

## Warrant

landingWidget collects every branch of every repository in the listing through landingModel, keeps their order and adds nothing else, and when the listing has no branch pushes the all-in-main line with the repositories' total and the checked time; landingWords sets the action to Send to the owner only in the conflict state and only when canSend and an owner are present, and to Try merging now only outside it, when canMerge and, on the board's short form, needsYou.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/cards.js § "landingWidget" =sha256:c8351a87d93303acd6872c030fbcb95ebb4937de3de16ef528c0a31339c446a6
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/cards.js § "landingWords" =sha256:8bc8b747c7956cef7d7dc5a706ea00a57cb4f41f3e7a57da8e84599867c88ad1
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-10T00:20:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "STATIC" =sha256:215b9e1360b7a608e6b5bc9f226cacf941e2aae8e1bdbd020e5e2f4db3659642
  note: board.html, jobs.html, board.js, jobs.js, surface.js and cards.js are removed, and the console serves no page of the jobs source's data (STATIC lists none). A source's screens are now an app it serves in app.html's sandboxed frame (A0328), and what that app draws is the app's.

## References
