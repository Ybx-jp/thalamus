---
id: A0290-finding-widget-cap-never-hides-a-dispatched-card
kind: claim
stated: 2026-12-01T22:21:21-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 22f3a7b52e0d6931d554e2f30305fe80f412ee0dbbcc7b3c2c24c8f9357c4bab
---

## Assertion

The board's findings widget names every finding the console holds in a dispatch state (working, needs you, fix ready, merging) to the jobs source on each evaluation, and the source serves each of them in addition to the widget's cap; the widget draws the cards in a dispatch state above the found cards, a card that needs you at the top.

## Scope

metric: which findings a findings widget's evaluation names as dispatched, and the order its cards are drawn in
cohort: the findings widget on the board page, over the console's dispatch records
condition: that a named finding is served past the cap is the jobs source's half of the contract (Binding.dispatched in jobs_source.openapi.json); a finding the source no longer serves is not drawn; at most 20 dispatched findings are named

## Grounds

- code: packages/thalamus-console/src/thalamus_console/board_dispatch.py § "active" =sha256:8fd31fa974a42a34de8e791569079f9b9718851668b8c6b56612398e111d12bb
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "activeDispatch" =sha256:40424a368c7e75c918e1af987049c3b01789aafb580092d175f82b274adc3eda
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "foundOrder" =sha256:828031cfc28667b2f2e0d0befaecdb0600437b7acd118da56076014091089276

## Warrant

active returns a card for every dispatch record whose state RANK maps to a number (needs_you 0; working, fix_ready and merging 1), needs you first, up to 20; activeDispatch asks the console for that list before the widget is evaluated and returns its ids, which evalWidget sends as the binding's dispatched field; foundOrder sorts the cards by that rank, a card with none after every ranked one, and keeps the source's order within a rank.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-01T23:20:46-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_dispatch.py § "active" =sha256:8fd31fa974a42a34de8e791569079f9b9718851668b8c6b56612398e111d12bb
  artifact: sha256:def0214821136817a4a0813bc8a532b049af38eae08fc007b0de20de80cfe51a
  note: propagated from a moved ground
- 2026-12-01T23:30:00-08:00 · corroborated · grade: argued · author: architect
  evidence: code: packages/thalamus-console/src/thalamus_console/board_dispatch.py § "_rank" =sha256:acdf24bd5e09776401f1c24bf640d3376b40f12a8ee684698ea9246a3fc4aae3
  note: active gained a `kind` argument (a job branch's dispatches) and the rank moved into _rank; for the default kind, qe-finding, the rank is RANK[state] as the assertion states, so the claim is unaffected.
- 2026-12-07T22:05:32-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_dispatch.py § "active" =sha256:8fd31fa974a42a34de8e791569079f9b9718851668b8c6b56612398e111d12bb
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-07T22:05:32-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "activeDispatch" =sha256:40424a368c7e75c918e1af987049c3b01789aafb580092d175f82b274adc3eda
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-07T22:05:32-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "foundOrder" =sha256:828031cfc28667b2f2e0d0befaecdb0600437b7acd118da56076014091089276
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-07T22:12:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "itemOrder" =sha256:a01f96784a2c26870390b1b1872583e3285430d77fd131e5f48b4de18be1a547
  note: board_dispatch.py, activeDispatch and foundOrder are removed: the console holds no dispatch records and names none to the source. An items widget orders the cards by the source's own rank (itemOrder), and serving every ranked row whatever the limit is the source's (docs/console-jobs-source.md, Item cards)

## References
