---
id: A0336-sheets-with-a-grabber-pull-down-to-close-on-the-roster-and-document-sheet
kind: claim
stated: 2026-12-11T08:35:22-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: ae0d5f70a1662c9e41a342a1f899c5dbff04b28c9168c19b8954f55b34dd2027
---

## Assertion

A console sheet that draws a grabber bar closes when it is dragged down: the sheet follows the drag, which starts anywhere on it while everything between the finger and the sheet is scrolled to its top, and a release past a quarter of its height (at most 120 px) or a downward flick faster than 0.5 px per ms closes it, while anything less puts it back. The gesture is live only while the bar is rendered, and the bar is not rendered on the desktop surface.

## Scope

metric: whether a sheet with a grabber bar closes on a downward drag, and where the bar is drawn
cohort: the roster and the document sheet, the two sheets static/sheet.js's gesture is wired to
condition: a mouse drags from the bar alone; the roster's drag starts on its header only; an app frame's own sheet carries its own copy of the gesture and is outside this entry

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/sheet.js § "swipeCloses" =sha256:16b7ba9570d828a4b56404ea20e3539edf0375a9a24cf53180f17e674a1fc14c
- js: packages/thalamus-console/src/thalamus_console/static/sheet.js § "sheetSwipe" =sha256:4d7cbde9a8fea302883178ef3a6f3a142a9cd862d13c05a80c928d33d9a9c7df

## Warrant

swipeCloses is the release rule and sheetSwipe the only gesture: it does nothing unless the bar it is handed is connected, laid out and not visibility-hidden, and it listens for the rest of a touch on the element the touch began on, so a repaint that replaces that element does not drop the drag. tests/js/sheet.test.mjs drives the gesture, and fails on any -grab or -grip class the stylesheets declare that is drawn without a sheetSwipe call beside it or is not hidden at the desktop width.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console.md · standing · cites-as-live
