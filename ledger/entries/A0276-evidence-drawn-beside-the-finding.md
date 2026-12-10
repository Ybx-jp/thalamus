---
id: A0276-evidence-drawn-beside-the-finding
kind: claim
stated: 2026-11-28T23:02:25-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 9d4c716d1b4e0210989c0e7413ab8ccdb5e1f9395034c78bf7e6bfffb79b38cd
---

## Assertion

A finding whose source sends evidence draws it on its row as one button, named by the evidence's summary, that opens the finding sheet at the evidence, and draws it whole in the sheet between why it matters and the original text; the strip and the section are drawn exactly when the source sends evidence; and a finding's source link is drawn exactly when the source names a page by url, opening that page in a new tab.

## Scope

metric: where a finding's evidence and its source link appear on the board, the run page and the finding sheet
cohort: the Finding and Evidence shapes of jobs_source.openapi.json and surface.js's finding renderers
condition: evidence whose kind, groups or series the contract does not name is outside what the pages promise to draw

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/surface.js § "evidenceStrip" =sha256:d2b06f3ffd4ffb968532200451ed7378a7e9fece128b36b0b2660a7f69a3768f
- js: packages/thalamus-console/src/thalamus_console/static/surface.js § "sourceLink" =sha256:7f01ee3afacab89459adc0f18e13dca898c44498c5f2d3ebd09558563a1a1acb
- js: packages/thalamus-console/src/thalamus_console/static/surface.js § "findingSheet" =sha256:ed9038e7ecd5bbcb26c09346921b1c9f91851fc6874e20224bc19b9509818e87

## Warrant

evidenceStrip returns nothing without evidence and otherwise one button whose accessible name is the summary followed by ", open evidence", whose tap opens the sheet with `at` set to the evidence; findingSheet places the evidence section after the why and the doubt line and before the original-text fold, and draws no section when there is none; sourceLink returns a link only for a url and nothing for a run.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-11-30T14:43:31-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/surface.js § "findingSheet" =sha256:ed9038e7ecd5bbcb26c09346921b1c9f91851fc6874e20224bc19b9509818e87
  artifact: sha256:66bd9c017923a0fd376d49a89ab66ebafa1c617b5e2b526a6adc8908589d1385
  note: propagated from a moved ground
- 2026-11-30T14:45:00-08:00 · corroborated · grade: argued · author: main
  evidence: js: packages/thalamus-console/src/thalamus_console/static/surface.js § "findingSheet" =sha256:66bd9c017923a0fd376d49a89ab66ebafa1c617b5e2b526a6adc8908589d1385
  note: the sheet's section and grabber are built into variables and handed to sheetSwipe for the pull-down close; the evidence section's place between why it matters and the original text is unchanged
- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/surface.js § "evidenceStrip" =sha256:d2b06f3ffd4ffb968532200451ed7378a7e9fece128b36b0b2660a7f69a3768f
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/surface.js § "sourceLink" =sha256:7f01ee3afacab89459adc0f18e13dca898c44498c5f2d3ebd09558563a1a1acb
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/surface.js § "findingSheet" =sha256:66bd9c017923a0fd376d49a89ab66ebafa1c617b5e2b526a6adc8908589d1385
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-10T00:20:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "STATIC" =sha256:215b9e1360b7a608e6b5bc9f226cacf941e2aae8e1bdbd020e5e2f4db3659642
  note: board.html, jobs.html, board.js, jobs.js, surface.js and cards.js are removed, and the console serves no page of the jobs source's data (STATIC lists none). A source's screens are now an app it serves in app.html's sandboxed frame (A0328), and what that app draws is the app's.

## References
