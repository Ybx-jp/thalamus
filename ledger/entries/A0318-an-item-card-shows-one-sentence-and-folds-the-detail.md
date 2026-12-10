---
id: A0318-an-item-card-shows-one-sentence-and-folds-the-detail
kind: claim
stated: 2026-12-07T22:05:37-08:00
author: cl-master
grade: argued
supersedes: A0294-found-card-shows-one-sentence-and-folds-the-rest
verbatim_change: the fold moved from the findings widget's found card to every card of an items widget that carries no heading; a card with a heading, not a card in a dispatch state, is the one that draws neither plain nor detail
verbatim_sha: 7679f52df92488f0a1f26551baff2c033962aa3f1d781a10f893680a097adb89
---

## Assertion

A card in the board's items widget that carries no heading prints the source's plain sentence and keeps its detail hidden until a tap on Read more, which opens the detail in place under the sentence and becomes Show less; a card whose detail is null, missing or empty has no Read more.

## Scope

metric: what a card shows of its item before and after a tap on its Read more button
cohort: cards without a heading in the board page's items widget
condition: the open state is held per card while the page is open and is stored nowhere; a card with a heading draws its heading, now line, lines and question in place of the plain sentence and the detail

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/board.js § "cardModel" =sha256:fee8b56c4c6900750db56cfad3b6ca7e7acb1ba5e1e37462c30cc8ebe5445fb5
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "paintItem" =sha256:c4f2156b6ba3c2fbddb85beddd003803b6a6d758933f265cf4b4de3a29af77c2
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "detailFold" =sha256:269c2e9c8845e4df06f5d00dbcce6f2b17d2567b5751eb9d2a1723d52aadc295

## Warrant

cardModel turns a falsy detail into null; paintItem draws cardState alone for a card with a heading, and otherwise the plain sentence and, only when the detail is present, what detailFold returns; detailFold builds the detail paragraph with hidden set unless the card is open and a button whose click flips the paragraph's hidden, its aria-expanded and its label between Read more and Show less.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "cardModel" =sha256:fee8b56c4c6900750db56cfad3b6ca7e7acb1ba5e1e37462c30cc8ebe5445fb5
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "paintItem" =sha256:c4f2156b6ba3c2fbddb85beddd003803b6a6d758933f265cf4b4de3a29af77c2
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "detailFold" =sha256:269c2e9c8845e4df06f5d00dbcce6f2b17d2567b5751eb9d2a1723d52aadc295
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-10T00:20:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "STATIC" =sha256:215b9e1360b7a608e6b5bc9f226cacf941e2aae8e1bdbd020e5e2f4db3659642
  note: board.html, jobs.html, board.js, jobs.js, surface.js and cards.js are removed, and the console serves no page of the jobs source's data (STATIC lists none). A source's screens are now an app it serves in app.html's sandboxed frame (A0328), and what that app draws is the app's. The console's /card and /view item routes went with it.

## References
