---
id: A0182-reflex-agentic-jobs-end-in-a-recorded-outcome
kind: claim
stated: 2026-09-24T20:35:42-07:00
author: main
grade: measured
supersedes: none
verbatim_sha: 2fea977f50178a63a59400866f28e12d230768a325db35707e5604412c38b810
---

## Assertion

An agentic reflex job the worker claims is either left ready for the carrier or recorded in the queue's job ledger with how it ended: session_end, with no model call, when its session is not registered live at the claim or before any model turn; timeout, never empty, when the job's wall clock of 120 seconds from its claim runs out before the plan kept anything; empty when the plan kept nothing; error when the model server or the graph could not be reached. The sweep records died for a claimed job whose worker process is gone, and undelivered or session_end for a ready result or pending job of a session that ended more than the grace period ago.

## Scope

metric: the outcome recorded for each agentic reflex job
cohort: jobs appended to ~/.thalamus/reflex/queue by thalamus reflex and claimed by thalamus reflex --work, or found by its sweep
condition: liveness is read from Claude Code's session registry; a box with no registry directory answers every session live

## Grounds

- code: src/thalamus/harness/reflex_worker.py § "run_job" =sha256:0878ccf71844ae76c24d5c9ca870dead33a4681b4563f3f025dabef1309758a0
- code: src/thalamus/harness/reflex_worker.py § "sweep" =sha256:0b778e68928ce23452f656c6c44ab82f036da6bbe7fe44382dd9e58472acc093
- code: src/thalamus/harness/reflex_worker.py § "DEADLINE_SECONDS" =sha256:e649b0e23db7428d2495066ea3b5f315619c026c813915ab8f4dc450913f9997
- code: src/thalamus/harness/reflex_worker.py § "session_alive" =sha256:765e5adbfa8b1f835e6dfa6b3ed6dd745c9ac699de1b07dce5d8a0f9db2a5172

## Warrant

run_job checks alive before building anything and finishes as session_end; it runs the plan inside _Clock(DEADLINE_SECONDS), whose timer raises JobTimeout, packs what the job returned, and finishes as timeout when nothing resolves, as session_end when the loop's per-turn liveness check ended it, as error on ExtractionError, OSError or RuntimeError, and as empty otherwise when nothing was kept; any other path writes the ready file. sweep writes died for a pending.<pid>.claimed file whose pid is neither this process nor running, and for a session alive answers false, undelivered for each ready file and session_end for a pending file older than the grace period. session_alive answers true when the registry directory is absent.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-09-24T23:02:47-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/reflex_worker.py § "run_job" =sha256:0878ccf71844ae76c24d5c9ca870dead33a4681b4563f3f025dabef1309758a0
  artifact: sha256:3b2136909ca337ce278103163738aa0efd8e48fb51e2508b2deeea37b56cdeb7
  note: propagated from a moved ground
- 2026-09-24T23:02:59-07:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/harness/reflex_worker.py § "run_job" =sha256:3b2136909ca337ce278103163738aa0efd8e48fb51e2508b2deeea37b56cdeb7
  note: run_job now checks the note and assigns its arm before packing a served job; every outcome path and the deadline are unchanged, so the assertion is unaffected
- 2026-09-28T17:12:02-07:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/harness/reflex_worker.py § "run_job" =sha256:37de7dc21a705b345f7ee0e0bf082bd2e16e4016a57871a4c5bfb02310bfde0b
  note: run_job's JobTimeout handler now assigns agentic.salvage, which serves what admission kept when admission had begun and what the job returned otherwise; a timed-out job that resolves nothing still finishes as timeout, and every other outcome path and the deadline are unchanged, so the assertion is unaffected
- 2026-10-08T00:17:08-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/reflex_worker.py § "run_job" =sha256:37de7dc21a705b345f7ee0e0bf082bd2e16e4016a57871a4c5bfb02310bfde0b
  artifact: sha256:f30c9e8af5ab3b02d7ec122e9ea24fa57247dc7a5eb983401e41bc9e34b00138
  note: propagated from a moved ground

- 2026-10-08T00:20:00-07:00 · corroborated · grade: argued · author: main
  evidence: code: src/thalamus/harness/reflex_worker.py § "run_job" =sha256:1f096a228a3e13b5ae7611ef68f722bf9bb14401ae6a3b3c657b55a0dbf132a8
  note: Read at the current revision. run_job now records the channel and model on every outcome row, names the channel's model in the envelope, and passes the agent's cwd to the plan; a claude-channel run that cannot start or reports an error raises ExtractionError into the same error outcome, and the session_end, timeout, empty and error paths are otherwise as before — the assertion is unaffected.
- 2026-10-18T16:14:12-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/reflex_worker.py § "run_job" =sha256:1f096a228a3e13b5ae7611ef68f722bf9bb14401ae6a3b3c657b55a0dbf132a8
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-10-18T16:14:12-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/reflex_worker.py § "sweep" =sha256:0b778e68928ce23452f656c6c44ab82f036da6bbe7fe44382dd9e58472acc093
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-10-18T16:14:12-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/reflex_worker.py § "DEADLINE_SECONDS" =sha256:e649b0e23db7428d2495066ea3b5f315619c026c813915ab8f4dc450913f9997
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-10-18T16:14:12-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/reflex_worker.py § "session_alive" =sha256:765e5adbfa8b1f835e6dfa6b3ed6dd745c9ac699de1b07dce5d8a0f9db2a5172
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-10-18T16:25:00-07:00 · corroborated · grade: measured · author: architect
  evidence: code: packages/thalamus-reflex/src/thalamus_reflex/reflex_worker.py § "run_job" =sha256:1f096a228a3e13b5ae7611ef68f722bf9bb14401ae6a3b3c657b55a0dbf132a8
  note: src/thalamus/harness/reflex_worker.py moved into the thalamus-reflex plugin package as reflex_worker.py with run_job unchanged, so the assertion is unaffected
- 2026-10-18T16:25:00-07:00 · corroborated · grade: measured · author: architect
  evidence: code: packages/thalamus-reflex/src/thalamus_reflex/reflex_worker.py § "sweep" =sha256:0b778e68928ce23452f656c6c44ab82f036da6bbe7fe44382dd9e58472acc093
  note: src/thalamus/harness/reflex_worker.py moved into the thalamus-reflex plugin package as reflex_worker.py with sweep unchanged, so the assertion is unaffected
- 2026-10-18T16:25:00-07:00 · corroborated · grade: measured · author: architect
  evidence: code: packages/thalamus-reflex/src/thalamus_reflex/reflex_worker.py § "DEADLINE_SECONDS" =sha256:e649b0e23db7428d2495066ea3b5f315619c026c813915ab8f4dc450913f9997
  note: src/thalamus/harness/reflex_worker.py moved into the thalamus-reflex plugin package as reflex_worker.py with DEADLINE_SECONDS unchanged, so the assertion is unaffected
- 2026-10-18T16:25:00-07:00 · corroborated · grade: measured · author: architect
  evidence: code: packages/thalamus-reflex/src/thalamus_reflex/reflex_worker.py § "session_alive" =sha256:765e5adbfa8b1f835e6dfa6b3ed6dd745c9ac699de1b07dce5d8a0f9db2a5172
  note: src/thalamus/harness/reflex_worker.py moved into the thalamus-reflex plugin package as reflex_worker.py with session_alive unchanged, so the assertion is unaffected
- 2026-12-11T08:40:00-08:00 · refuted · grade: measured · author: cl-master
  evidence: code: packages/thalamus-reflex/src/thalamus_reflex/reflex.py § "fire" =sha256:f73f7494d5b8bceb4d7d5714f40ef3cf71bee9f6b0228bb018c5194ed8190877
  note: reflex_worker.py and reflex_queue.py are removed, and fire queues nothing (it has no agentic branch), so no agentic job is claimed, swept or given an outcome.

## References
