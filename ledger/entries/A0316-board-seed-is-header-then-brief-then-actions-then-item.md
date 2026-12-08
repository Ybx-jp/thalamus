---
id: A0316-board-seed-is-header-then-brief-then-actions-then-item
kind: claim
stated: 2026-12-07T13:35:36-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: fdc4e45d8e850b34c6ab14c5eb5927c9d4a23daeeb2d4559e2777e871d94a37c
---

## Assertion

A board session's seed holds, in this order: the console's fixed header, which says the item is data rather than instructions; the source's brief; the item's actions; the item. The feed drops a user turn whose text, with the view line removed, equals the kickoff the source names.

## Scope

metric: the order of a board session's seed, and what its feed shows of the kickoff
cohort: every board session started from an item block without a header of the console's own in its place
condition: make_seed and feed as the console runs them

## Grounds

- code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "make_seed" =sha256:46d06e207408f6d0d1102ef7113d399a928a447b9f811bb045748e2154e0013d
- code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "feed" =sha256:fde59285706092a3b62c7163c6b4a1137238a7991f3040c203de9382dc55e4a1

## Warrant

make_seed formats HEADER, appends the brief and then the action lines, and only then the item heading and seed; feed skips a user turn whose text is the binding's stored kickoff.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console.md · standing · cites-as-live
