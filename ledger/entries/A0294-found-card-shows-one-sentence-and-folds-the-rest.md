---
id: A0294-found-card-shows-one-sentence-and-folds-the-rest
kind: claim
stated: 2026-12-02T00:04:05-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: d0f0eb11284daccb77d0aa97126eda708489f89f3391fe49167c59f40f7e1088
---

## Assertion

A found card in the board's findings widget prints the finding's plain sentence and keeps its detail hidden until a tap on Read more, which opens the detail in place under the sentence and becomes Show less; a finding whose detail is null, missing or empty has no Read more.

## Scope

metric: what a found card shows of a finding before and after a tap on its Read more button
cohort: found cards (no dispatch record) in the board page's findings widget
condition: the open state is held per card while the page is open and is stored nowhere; a card in a dispatch state draws neither plain nor detail

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/board.js § "detailFold" =sha256:20a1c08b7491bdc3123c94dcf5a7303920580b0aa0738468605246e301fb53d4
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "foundModel" =sha256:e976af94b5e635c2d677ef8adb54b3262c130a5a29b80b81c22ed530d3d0d82d

## Warrant

foundModel turns a falsy detail into null; detailFold builds the detail paragraph with hidden set unless the card is open and a button whose click flips the paragraph's hidden, its aria-expanded and its label between Read more and Show less; paintFound calls detailFold only for a found card with a detail.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console.md · standing · cites-as-live
