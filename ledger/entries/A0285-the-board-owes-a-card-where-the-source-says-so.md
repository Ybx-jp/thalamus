---
id: A0285-the-board-owes-a-card-where-the-source-says-so
kind: claim
stated: 2026-11-30T10:22:13-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 2786e0634aa58b68b56dc4881b5e25587c5ef9c2a2457c6f1b0f6543e78591ff
---

## Assertion

The board draws a shipped-by-itself card for each listed candidate that shipped by itself and whose acted field the source sent as false, and after a keep or undo it redraws from the candidate the source returned.

## Scope

metric: which candidates get a J5 card at the top of the board
cohort: the candidates GET candidates returned for the scope chip's value, as candModel reads them
condition: a candidate without an acted field reads as acted

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/board.js § "owesNotice" =sha256:0842ec4c8d8729223b54ce33d5a27a7e35ea32bac9d7cd2c948fbd144c6fa917
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "updateCand" =sha256:7716f59b4275db41025f578324436258f612ae1d7b1b5fbe2ed52039a5e47ac6

## Warrant

owesNotice is true only for status shipped, shipped_by itself and acted false, and renderNotices draws a J5 card for exactly the candidates it accepts; decide passes the source's reply to updateCand, which replaces the stored candidate and redraws the notices from it. tests/js/board.test.mjs holds owesNotice to each combination.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "owesNotice" =sha256:0842ec4c8d8729223b54ce33d5a27a7e35ea32bac9d7cd2c948fbd144c6fa917
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "updateCand" =sha256:7716f59b4275db41025f578324436258f612ae1d7b1b5fbe2ed52039a5e47ac6
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-10T00:20:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "STATIC" =sha256:215b9e1360b7a608e6b5bc9f226cacf941e2aae8e1bdbd020e5e2f4db3659642
  note: board.html, jobs.html, board.js, jobs.js, surface.js and cards.js are removed, and the console serves no page of the jobs source's data (STATIC lists none). A source's screens are now an app it serves in app.html's sandboxed frame (A0328), and what that app draws is the app's.

## References
