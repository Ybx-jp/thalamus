---
id: A0283-the-pair-card-names-no-run
kind: claim
stated: 2026-11-30T09:53:26-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 33c8e805f778c64ed69d74bcce33c9ed31ff85356e226acb712b89c1c93859d4
---

## Assertion

The board's pair card composes every word it prints about a run from that run's place in the drawing order the source sent and from its counts, and sends each pick as a new row, whose note-only repeat carries changed_from null and the original pick's ms_to_pick, from and opened.

## Scope

metric: what the pair card prints about which run is which, and the body of each pick it sends
cohort: every label, tab, line and meta pairSide composes, and every body pickBody builds for board.js's sendPick and sendNote
condition: the keys and the order are the source's, chosen at random per pair

## Grounds

- js: packages/thalamus-console/src/thalamus_console/static/board.js § "pairSide" =sha256:c3e746987c56b1ae25d466f82af69817bff2f152111f1d6d096fd5ec23ccc0d8
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "pickBody" =sha256:504925b1bad3f036f550256b01d2e7073f7daeb3ee18dc8ca7eb6f2458bd0569
- js: packages/thalamus-console/src/thalamus_console/static/board.js § "sendNote" =sha256:8f6e60d6f1366a71bfc648827de11138626a168681b129d3a1e01f4f3c595bf1

## Warrant

pairSide builds every word the card and sheet print about a run from RUN_NAMES and counts, never from the key; pickBody sends changed_from only when the caller names the pick it replaces; sendNote passes changedFrom null with the ms, opened and from recorded on the first pick. tests/js/board.test.mjs asserts no printed word names an arm and that a pick body carries exactly the fields N9 §9 names; tests/js/spec-render.test.mjs asserts no run key is printed for the spec's example.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "pairSide" =sha256:c3e746987c56b1ae25d466f82af69817bff2f152111f1d6d096fd5ec23ccc0d8
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "pickBody" =sha256:504925b1bad3f036f550256b01d2e7073f7daeb3ee18dc8ca7eb6f2458bd0569
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: js: packages/thalamus-console/src/thalamus_console/static/board.js § "sendNote" =sha256:8f6e60d6f1366a71bfc648827de11138626a168681b129d3a1e01f4f3c595bf1
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-10T00:20:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "STATIC" =sha256:215b9e1360b7a608e6b5bc9f226cacf941e2aae8e1bdbd020e5e2f4db3659642
  note: board.html, jobs.html, board.js, jobs.js, surface.js and cards.js are removed, and the console serves no page of the jobs source's data (STATIC lists none). A source's screens are now an app it serves in app.html's sandboxed frame (A0328), and what that app draws is the app's.

## References
