---
id: A0293-job-branch-widget-lists-every-unmerged-branch
kind: claim
stated: 2026-12-01T23:41:17-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 5086d106d2ae618c006cf7f53e53e70187454fd61d7256b513d84a162bd8fc4d
---

## Assertion

The board's job-branch widget draws a row for every branch in the jobs source's landing listing, in the listing's order, plus each job-branch dispatch the console still ranks that the listing no longer holds; a row offers Send to its owner only for a branch the source marks sendable, Try merging now on the board only for a mergeable branch that needs the operator, and with no branch in the listing the widget prints the all-in-main line and the listing's check time instead of nothing.

## Scope

metric: which rows and pushes the board's job-branch widget draws for a landing listing and the console's ranked job-branch dispatches
cohort: the board page's job-branch widget
condition: the order (needs you first, then oldest), needs_you and can_send/can_merge are the jobs source's (LandingList in jobs_source.openapi.json); a source that answers 404 for the listing gets no widget (board.js loadLanding)

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "landingWidget" =sha256:df365cae238909a763cebafab6dc0759e19667718a20ab6ba41cfa4d09dcfb69
- js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "landingWords" =sha256:363288d6e35d881b1bf214070fff743a75a9720b5f095c9f1a9c3d7e4f11c0ad

## Warrant

landingWidget collects every branch of every repository in the listing through landingModel, keeps their order, appends an entry for each ranked dispatch whose id the listing does not hold, and when the listing has no branch pushes the all-in-main line with the checked time; landingWords sets the action to Send to the owner only when canSend and an owner are present, and to Try merging now only when canMerge and, on the board's short form, needsYou.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-02T00:03:40-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "landingWidget" =sha256:df365cae238909a763cebafab6dc0759e19667718a20ab6ba41cfa4d09dcfb69
  artifact: sha256:73d53fa6144971b07f9b467d6a494360e902da396e2e80548577cfcde7d3c72b
  note: propagated from a moved ground

- 2026-12-02T00:03:40-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "landingWords" =sha256:363288d6e35d881b1bf214070fff743a75a9720b5f095c9f1a9c3d7e4f11c0ad
  artifact: sha256:10aba3c3ccb9fd641447cd378c6a007d315de7d30ce11ebff05e2b63d7fd6d86
  note: propagated from a moved ground

- 2026-12-02T00:05:00-08:00 · corroborated · grade: argued · author: main
  evidence: js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "landingWidget" =sha256:73d53fa6144971b07f9b467d6a494360e902da396e2e80548577cfcde7d3c72b
  note: The empty line now prints the repositories' total of job branches beside the check time, and a ranked dispatch the listing no longer holds asks landing/<id> for its branch instead of parsing the id; every row, the order and the appended dispatches are unchanged.
- 2026-12-02T00:05:00-08:00 · corroborated · grade: argued · author: main
  evidence: js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "landingWords" =sha256:10aba3c3ccb9fd641447cd378c6a007d315de7d30ce11ebff05e2b63d7fd6d86
  note: The waiting mono line gains the next scheduled try and a merged branch its commit count; the actions are unchanged: Send only with canSend and an owner, Try merging now only with canMerge and, on the board, needsYou.
- 2026-12-07T13:36:09-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "landingWords" =sha256:10aba3c3ccb9fd641447cd378c6a007d315de7d30ce11ebff05e2b63d7fd6d86
  artifact: sha256:7fa30bb45971d6d79dce8ddd2efcb4361a47a6f35fb7c513a71ab87b2f94225d
  note: propagated from a moved ground

- 2026-12-07T13:36:18-08:00 · corroborated · grade: argued · author: architect
  evidence: js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "landingWords" =sha256:7fa30bb45971d6d79dce8ddd2efcb4361a47a6f35fb7c513a71ab87b2f94225d
  note: landingWords now passes the row's source-supplied feature to featureOf; which rows are drawn and which pushes they offer are unchanged
- 2026-12-07T22:05:32-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "landingWidget" =sha256:73d53fa6144971b07f9b467d6a494360e902da396e2e80548577cfcde7d3c72b
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-07T22:05:32-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/dispatch.js § "landingWords" =sha256:7fa30bb45971d6d79dce8ddd2efcb4361a47a6f35fb7c513a71ab87b2f94225d
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-07T22:12:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0317-job-branch-widget-lists-the-listing-and-pushes-only-what-the-source-marks · supersedes
  note: the console holds no job-branch dispatches, so the widget no longer appends ranked dispatches the listing lacks; landingWidget and landingWords moved from dispatch.js to cards.js, and the pushes and the empty line are unchanged.

## References
