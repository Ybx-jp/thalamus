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

- 2026-12-07T22:05:32-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "make_seed" =sha256:46d06e207408f6d0d1102ef7113d399a928a447b9f811bb045748e2154e0013d
  artifact: sha256:64c0c97325e6a814a4a1420c3467b6d226cecab8f1f5ad4a66f4e12fefb8c0aa
  note: propagated from a moved ground
- 2026-12-07T22:12:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "make_seed" =sha256:64c0c97325e6a814a4a1420c3467b6d226cecab8f1f5ad4a66f4e12fefb8c0aa
  note: make_seed lost its `header` parameter, so the console's own header now heads every board session's seed; the order header, brief, actions, item is unchanged. The assertion is unaffected.
- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "make_seed" =sha256:64c0c97325e6a814a4a1420c3467b6d226cecab8f1f5ad4a66f4e12fefb8c0aa
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "feed" =sha256:fde59285706092a3b62c7163c6b4a1137238a7991f3040c203de9382dc55e4a1
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "make_seed" =sha256:3c378c96c07cc87d138542631201655b7e3476713825af200f6226ac46b71063
  note: make_seed moved to app_sessions.py with the rename of board sessions to app sessions; the header now lists the app_* tools and says the session was started from an app in the console, and the action lines name app_act. The order header, brief, actions, item is unchanged. The assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "feed" =sha256:fde59285706092a3b62c7163c6b4a1137238a7991f3040c203de9382dc55e4a1
  note: feed moved unchanged to app_sessions.py with the rename of board sessions to app sessions. The assertion is unaffected.

- 2026-12-13T13:40:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0346-an-app-session-seed-is-header-then-instructions-then-context · supersedes
  note: The seed is now the header, the spec's instructions and its context; the brief, the item's actions and the item are gone, and the feed no longer drops a kickoff.

## References
