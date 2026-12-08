---
id: A0305-a-chess-board-command-needs-a-chess-game-session-and-checked-fields
kind: claim
stated: 2026-12-02T12:53:54-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: 16f17b5a4a5fd25c2c15d7d570184eb11a9ec7f84c1df5947c0d62c7db004117
---

## Assertion

A board command (board_draw) reaches a chess-game session's channel only from a session bound to a chess-game item, and only after every field has passed a shape check: the clear word, a FEN or a ply, UCI moves, arrows and squares with their square names and role words, and their counts; each event is stamped as the coach's.

## Scope

metric: what a board_draw call can write to the channel
cohort: every board session, whatever its item kind
condition: the console's own tool route; the app's page re-checks what it is handed

## Grounds

- code: packages/thalamus-console/src/thalamus_console/board_chess.py § "validate_draw" =sha256:4965d0e9fff3cbfeabaca14b44d3748e472ebf6bda1d3e1955574de507904b36
- code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "tool" =sha256:448745eae9bbc2201f3008bcc92751b025f4fe8be23e4c5313736813317cc367

## Warrant

tool refuses a draw with 409 when the binding's item kind is not chess-game, and otherwise appends only what validate_draw returns; validate_draw raises on an unknown field, an out-of-range or mistyped value, or a count over its limit, and always sets by to coach.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-07T13:36:09-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_chess.py § "validate_draw" =sha256:4965d0e9fff3cbfeabaca14b44d3748e472ebf6bda1d3e1955574de507904b36
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-07T13:36:09-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "tool" =sha256:448745eae9bbc2201f3008bcc92751b025f4fe8be23e4c5313736813317cc367
  artifact: sha256:b1d5d5aacb73301106e12fe1292ed8b8f8798a854113cb80c0412318cd483e85
  note: propagated from a moved ground

- 2026-12-07T13:36:18-08:00 · refuted · grade: argued · author: architect
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "_act" =sha256:6fb521967657050bd007c5401af9b23626aeddd2b885f1b46065f1cb78c6ff06
  note: board_draw and board_chess.py are removed: the console holds no item kind's commands. An app action is now board_act, checked by the jobs source against the item before any event is appended (A0315)

## References
