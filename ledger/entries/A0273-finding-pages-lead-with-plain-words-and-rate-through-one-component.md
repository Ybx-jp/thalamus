---
id: A0273-finding-pages-lead-with-plain-words-and-rate-through-one-component
kind: claim
stated: 2026-11-28T13:34:09-08:00
author: frontend
grade: argued
supersedes: A0269-no-status-word-for-the-normal-run
verbatim_change: a finding was a meta line, an optional title, an observation and a source link; it now leads with a plain headline and why, carries its technical text and its newest rating, and is rated through one component whose verdicts and reasons arrive as data, a tap storing the verdict alone and Done the reasons and note
verbatim_sha: 90c9bbd28a275017618820aa809ca363f6ae7d0ca9dbb7c38c20559787de8f83
---

## Assertion

The jobs-source contract sends a run's or stage's status when it is running, failed, found nothing or skipped, and otherwise a right-hand word that says what it produced; a finding reaches the pages leading with plain words, as a meta line, a headline, why it matters where there is one, its technical title and observation when a plain block exists, a short source link and its newest rating, and every place a verdict is given draws it through one component whose verdicts and reasons arrive as data, where a verdict tap stores the verdict alone, switching verdict keeps the writing reasons and the note in the panel and drops the old verdict's own reasons, and Done stores the verdict with the picked reasons and the note; and a board widget's result carries a view-mode source line in words beside the table names the board prints in edit mode.

## Scope

metric: which words the jobs and board pages can receive for a run's status, a finding, its rating and a widget's footer, and what a verdict tap stores
cohort: the RunStatus, RunRef, Finding, Rating, RatingSet, FindingSource and EvalSource shapes of jobs_source.openapi.json, and the pages that render them
condition: a source that sends a shape the contract does not name is outside what the pages promise to draw

## Grounds

- code: tests/test_console_jobs_spec.py § "test_the_tone_vocabulary_is_closed_and_runs_map_one_to_one" =sha256:f85f2d8f2bc48134c736b8a4b63f15a0ff7d25c561ee418d2f3f4886b6d74e79
- js: packages/thalamus-console/src/thalamus_console/static/surface.js § "findingCard" =sha256:96ddd05aeccb56486c0fbc7e278bc4bf325017f28fa17ef1a351b6975a0e4276
- js: packages/thalamus-console/src/thalamus_console/static/surface.js § "verdictBody" =sha256:c0c84161494192ea5b1b9845797e6197edc0f9888da6e8ea0d804978af609a6d
- js: packages/thalamus-console/src/thalamus_console/static/surface.js § "switchDraft" =sha256:07f74383aed1c71128edbaf1e02d106f85ed848870ec6da5e063e25983ef9ec4
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "cardFoot" =sha256:ec8c5e06805554941f0b34ecc310184420213ae1a72a334451e37d0a283e49ef

## Warrant

The spec test pins RunStatus's closed word set to failed, running, found nothing and skipped, and every example in the contract validates against its schema in the same file, so a source example that sends notable or silent as a status fails the suite; findingCard prints the meta, headline and why without branching on their values, opens the sheet for the rest, and draws its verdicts from the rating set it is handed rather than from a list of its own; verdictBody sends a tap's label alone; switchDraft keeps the writing reasons and the note in the draft and drops the old verdict's reasons, which the panel's Done then sends whole; cardFoot prints the source line outside edit mode and the foot's table names inside it.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-11-28T23:17:03-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/surface.js § "findingCard" =sha256:96ddd05aeccb56486c0fbc7e278bc4bf325017f28fa17ef1a351b6975a0e4276
  artifact: sha256:3733db4da487fafee1c49bbcf347f8f993d4d99eeec9bd54dab6ba1da5a6a7b0
  note: propagated from a moved ground

- 2026-11-28T23:26:31-08:00 · corroborated · grade: argued · author: main
  evidence: js: packages/thalamus-console/src/thalamus_console/static/surface.js § "findingCard" =sha256:3733db4da487fafee1c49bbcf347f8f993d4d99eeec9bd54dab6ba1da5a6a7b0
  note: findingCard now also draws the evidence strip (A0276) and draws the source link only when a finding carries no evidence; it still prints the meta, headline and why without branching on their values, opens the sheet for the rest, and draws its verdicts through ratingBlock from the rating set it is handed. The assertion is unaffected.
- 2026-12-01T22:20:30-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "cardFoot" =sha256:ec8c5e06805554941f0b34ecc310184420213ae1a72a334451e37d0a283e49ef
  artifact: sha256:346a58bb64c0ddec77c08804929cd12e51af57c36b2a3d9e315c8550a9491b3f
  note: propagated from a moved ground
- 2026-12-01T22:20:38-08:00 · corroborated · grade: argued · author: main
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "cardFoot" =sha256:346a58bb64c0ddec77c08804929cd12e51af57c36b2a3d9e315c8550a9491b3f
  note: cardFoot now also gives the findings widget the inbox's "N more ›" line outside edit mode; it still prints the source line outside edit mode and the foot's table names inside it. The assertion is unaffected.
- 2026-12-07T22:05:32-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "cardFoot" =sha256:346a58bb64c0ddec77c08804929cd12e51af57c36b2a3d9e315c8550a9491b3f
  artifact: sha256:e16aa4b18545ebba6793923ba0f954bb7aaeca35a66958944c8e9003e9b1492d
  note: propagated from a moved ground
- 2026-12-07T22:12:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "cardFoot" =sha256:e16aa4b18545ebba6793923ba0f954bb7aaeca35a66958944c8e9003e9b1492d
  note: the findings widget's kind is renamed items, and cardFoot gives it the inbox's "N more ›" line under that name; it still prints the source line outside edit mode and the foot's table names inside it. The assertion is unaffected.
- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: code: tests/test_console_jobs_spec.py § "test_the_tone_vocabulary_is_closed_and_runs_map_one_to_one" =sha256:f85f2d8f2bc48134c736b8a4b63f15a0ff7d25c561ee418d2f3f4886b6d74e79
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/surface.js § "findingCard" =sha256:3733db4da487fafee1c49bbcf347f8f993d4d99eeec9bd54dab6ba1da5a6a7b0
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/surface.js § "verdictBody" =sha256:c0c84161494192ea5b1b9845797e6197edc0f9888da6e8ea0d804978af609a6d
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/surface.js § "switchDraft" =sha256:07f74383aed1c71128edbaf1e02d106f85ed848870ec6da5e063e25983ef9ec4
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "cardFoot" =sha256:e16aa4b18545ebba6793923ba0f954bb7aaeca35a66958944c8e9003e9b1492d
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-10T00:20:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "STATIC" =sha256:215b9e1360b7a608e6b5bc9f226cacf941e2aae8e1bdbd020e5e2f4db3659642
  note: board.html, jobs.html, board.js, jobs.js, surface.js and cards.js are removed, and the console serves no page of the jobs source's data (STATIC lists none). A source's screens are now an app it serves in app.html's sandboxed frame (A0328), and what that app draws is the app's. The status, finding and rating shapes left the jobs source contract with them (jobs_source.openapi.json).

## References
