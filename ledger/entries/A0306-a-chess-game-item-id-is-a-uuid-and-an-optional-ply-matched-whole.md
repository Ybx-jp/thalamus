---
id: A0306-a-chess-game-item-id-is-a-uuid-and-an-optional-ply-matched-whole
kind: claim
stated: 2026-12-02T12:54:10-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: 4fdf58c25326c0ce4623316216c2d8e57a167a72adfa750b145713a710426431
---

## Assertion

A chess-game item id is a lower-case uuid, optionally followed by an underscore and a ply of 0 to 999 with no leading zero, matched whole by the console and by the board page.

## Scope

metric: which ids the board accepts for a chess-game item
cohort: every request that names a chess-game item, from the page or the console's routes
condition: the jobs source checks its own path pattern again

## Grounds

- code: packages/thalamus-console/src/thalamus_console/board_chess.py § "GAME_ID" =sha256:a841010c5f9957295fe8cb9267853bc5bbad4eaecfd32f55e78806ab8ce1a146
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "SESSION_ITEMS" =sha256:e7afed9e21dfc198bab4f48b9f27f157f80f0e5da14e1489c6fa9ee08a51ec14

## Warrant

Both patterns are anchored at both ends, hold a lower-case 8-4-4-4-12 hex uuid and an optional underscore-and-ply group, and contain no character outside letters, digits, hyphen and underscore, so neither can carry a path.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-07T13:36:09-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_chess.py § "GAME_ID" =sha256:a841010c5f9957295fe8cb9267853bc5bbad4eaecfd32f55e78806ab8ce1a146
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-07T13:36:09-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "SESSION_ITEMS" =sha256:e7afed9e21dfc198bab4f48b9f27f157f80f0e5da14e1489c6fa9ee08a51ec14
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-07T13:36:18-08:00 · refuted · grade: argued · author: architect
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "_item_path" =sha256:40e6c01eddae21d999ddd24e096d8ef838fd1fbc1e9a171576117de7318a6c54
  note: the console no longer holds a per-kind id grammar: every kind and id is matched whole against one shape (KIND, ITEM_ID), and which kinds exist is the jobs source's

## References
