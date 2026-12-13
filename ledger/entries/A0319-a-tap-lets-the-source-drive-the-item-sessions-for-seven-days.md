---
id: A0319-a-tap-lets-the-source-drive-the-item-sessions-for-seven-days
kind: claim
stated: 2026-12-07T22:05:37-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 444e820c8647f2e5bd3b5bdceb0eaa42aa05d34e73fe92740481628c7ce09bcd
---

## Assertion

A tap on an item's card is recorded under the board directory before it is relayed to the jobs source. The source's calls on that item's sessions (start, status, say, close) are accepted only with the jobs token as a bearer and only while the item's last tap is under seven days old, and nothing but a tap renews that. A session is started in a role, empty for one the operator starts; a live session is reused only for the same role, and an item has at most two live.

## Scope

metric: which calls under /api/items/<kind>/<id>/sessions the console accepts, and when a start reuses or refuses
cohort: the console's board items, over the tap records and the bindings of their sessions
condition: the console has no authentication of its own beyond the bearer token on these routes (board_items' module docstring), so the tap record bounds what the source reaches, not what a local process can do; a session counts as live while its window runs or for STARTING_S after it was started without reaching the pin ledger

## Grounds

- code: packages/thalamus-console/src/thalamus_console/board_items.py § "TAP_TTL_S" =sha256:21d02b316189d06ef2b062984fc7ca0548e8ba3f193d5d61917e6b8d37d88235
- code: packages/thalamus-console/src/thalamus_console/board_items.py § "tap_fresh" =sha256:3e3b8a4cc7d6fe0e85d7af478732c1c4d799d4ba2bc31ab3619e3ce2a279d9e0
- code: packages/thalamus-console/src/thalamus_console/board_items.py § "do" =sha256:725a1822e4919f7ed8acfd7308e73293864500ca531ecd7f557c8b31c693e349
- code: packages/thalamus-console/src/thalamus_console/board_items.py § "source_handle" =sha256:8f91a07f6ab643f7a9a680ded7899f76c48dfbd2d7887e5fd1b8e36a0dd7632c
- code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "MAX_LIVE" =sha256:014e31ece0d0ac0c1be90c3eeceab036c9c8209cf3506c8a12ae5e267dae24d4
- code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "start" =sha256:00358e52cd0e2e838f839dd77c31e090c63213b55396ee8b55161dc6c15cfb57

## Warrant

do calls record_tap before host.source relays the tap, and record_tap is the only writer of a tap record; source_handle answers 401 unless the Authorization header carries the jobs token and tap_fresh reads the item's tap as under TAP_TTL_S (seven days) old, before it dispatches to start, status, say or close; start returns the newest live binding whose role equals the one asked for, refuses with 409 once MAX_LIVE (two) are live, and takes an empty role by default, which is what start_item passes for the operator's session.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_items.py § "TAP_TTL_S" =sha256:21d02b316189d06ef2b062984fc7ca0548e8ba3f193d5d61917e6b8d37d88235
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_items.py § "tap_fresh" =sha256:3e3b8a4cc7d6fe0e85d7af478732c1c4d799d4ba2bc31ab3619e3ce2a279d9e0
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_items.py § "do" =sha256:725a1822e4919f7ed8acfd7308e73293864500ca531ecd7f557c8b31c693e349
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_items.py § "source_handle" =sha256:8f91a07f6ab643f7a9a680ded7899f76c48dfbd2d7887e5fd1b8e36a0dd7632c
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "MAX_LIVE" =sha256:014e31ece0d0ac0c1be90c3eeceab036c9c8209cf3506c8a12ae5e267dae24d4
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:13:19-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_sessions.py § "start" =sha256:00358e52cd0e2e838f839dd77c31e090c63213b55396ee8b55161dc6c15cfb57
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_items.py § "TAP_TTL_S" =sha256:21d02b316189d06ef2b062984fc7ca0548e8ba3f193d5d61917e6b8d37d88235
  note: board_items.py is renamed app_items.py; TAP_TTL_S moved unchanged. What the assertion calls the board directory is now the app sessions directory, ~/.thalamus/apps/ (THALAMUS_APPS_DIR). The assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_items.py § "tap_fresh" =sha256:3e3b8a4cc7d6fe0e85d7af478732c1c4d799d4ba2bc31ab3619e3ce2a279d9e0
  note: tap_fresh moved unchanged to app_items.py with the rename of board sessions to app sessions. The assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_items.py § "do" =sha256:725a1822e4919f7ed8acfd7308e73293864500ca531ecd7f557c8b31c693e349
  note: do moved unchanged to app_items.py with the rename of board sessions to app sessions; the tap records record_tap writes now sit under the apps directory. The assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_items.py § "source_handle" =sha256:8f91a07f6ab643f7a9a680ded7899f76c48dfbd2d7887e5fd1b8e36a0dd7632c
  note: source_handle moved unchanged to app_items.py with the rename of board sessions to app sessions. The assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "MAX_LIVE" =sha256:014e31ece0d0ac0c1be90c3eeceab036c9c8209cf3506c8a12ae5e267dae24d4
  note: MAX_LIVE moved unchanged to app_sessions.py with the rename of board sessions to app sessions. The assertion is unaffected.

- 2026-12-10T09:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_sessions.py § "start" =sha256:91cd5b3f95cf1c18f08a8a6b0ab045cd5b734288149d116f1eb7b8a88befe055
  note: start moved to app_sessions.py with the rename of board sessions to app sessions; the binding env it sets is THALAMUS_APP_BINDING and its seeds go under the apps directory. Role reuse, the MAX_LIVE refusal and the empty default role are unchanged. The assertion is unaffected.

- 2026-12-13T13:40:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_routes.py § "source_handle" =sha256:6383fbd545063d93c488c45bf345fe8fb9bc01566896a98509da25eb5d2a370f
  note: Taps, the tap record and its seven days, roles and the limit of two live sessions per item are removed with items. The source's session calls are /api/sessions and /api/host, accepted on its token alone (A0344), and a start with a key answers the app's session with that key that has not ended (A0340).

## References
