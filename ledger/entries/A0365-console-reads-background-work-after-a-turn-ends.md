---
id: A0365-console-reads-background-work-after-a-turn-ends
kind: claim
stated: 2026-12-25T13:33:33-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: a3348ac171c91656f05be78c3b3d8a21d44dd58e0357fc4d97ac11d7480ce8a7
---

## Assertion

The console treats a Claude Code session as past its turn, and serves its prompt cache clock, in both states Claude Code reports while a background task is still out: status `shell`, which it writes when a turn ends with a background shell or monitor running and which the console words `idle`, and status `busy` when the transcript's last turn closed with a `turn_duration` record carrying `pendingBackgroundAgentCount` and that record is newer than every main-thread user or assistant record. With a background agent out the status stays `busy` across the turn's end, the same status a running turn has, so the transcript decides between them; any other `busy` session is read as running a turn and its clock is withheld.

## Scope

metric: whether a session whose turn is over and whose background task is still out is served a cache clock, and a session running a turn is not
cohort: Claude Code 2.1.358 session descriptors and transcripts
condition: Claude Code only; one kind of task out at a time was measured for the status

## Grounds

- code: packages/thalamus-console/src/thalamus_console/dispatch.py § "SHELL_STATUS" =sha256:9017f98c7c73a4e8eff500d37730dac8afc3a2a985727416f13ae5d2451937e5
- code: packages/thalamus-console/src/thalamus_console/prompt_cache.py § "ends_turn_awaiting_agents" =sha256:d43f50b19f1a919d5665c88f729054fa619e8cbe7cd55f2515a9531382b94baa
- code: packages/thalamus-console/src/thalamus_console/prompt_cache.py § "CacheClock" =sha256:879604eca7d71ca45485c51e604f40f30406929cbd3bc5de58982e01582c9ca4
- code: packages/thalamus-console/src/thalamus_console/server.py § "_cache_shown" =sha256:82383ffb1eaa3522533dc1115faa80ff93d84fe44b5854bbd9fb622717492758
- code: packages/thalamus-console/src/thalamus_console/server.py § "attach_blocked" =sha256:72cb4a4e83bccd16ff80e78db8c9a7d7e2b8a1c6d3ca49d913c311748b292cd2
- entry: A0278-console-blocked-means-claude-code-is-waiting-on-a-human · distinguishes
- entry: A0312-console-reads-prompt-cache-clock-from-usage · distinguishes

## Warrant

Status, measured by qe for issue #592 on 2.1.358 by recording a session's descriptor across turns that ended with one task out: nothing out, `busy` to `idle`; a background shell or a monitor, `busy` to `shell`; a background agent, `busy` with its transition stamp unmoved from before the turn's end until after the agent's. The nothing-out turn is the control. The measurement is qe's, recorded in the docstring of tests/qe/cases/console_cache_clock_background.py; this entry's author did not repeat it. The vendor's reference registered as claude-code-agent-view-session-status names only busy, waiting and idle, so `shell` rests on the measurement alone. Transcripts, read separately on 2026-12-25: 134 `turn_duration` records carry `pendingBackgroundAgentCount` in the main transcripts of the previous three weeks, written by versions 2.1.337 to 2.1.358, 10 of them by 2.1.358. In all 134 the next user or assistant record is a main-thread user record, which starts the next turn. `CacheClock` sets its flag on that record and clears it on the next main-thread user or assistant record, and `_cache_shown` asks for the flag only when the status is `busy`. `attach_blocked` words `shell` as `idle`, which is what lets `_cache_shown` serve the clock there without the transcript. A0278 is about the same function and a different field, `blocked`, which stays false for `shell`; A0312 is about what the clock says, this entry about when it is served.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-26T16:04:07-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/dispatch.py § "SHELL_STATUS" =sha256:9017f98c7c73a4e8eff500d37730dac8afc3a2a985727416f13ae5d2451937e5
  artifact: sha256:eeba1b08fe93567f7a7e4541a69592b9c0890814d9793746164116dea49f07eb
  note: propagated from a moved ground
- 2026-12-26T16:04:07-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/dispatch.py § "SHELL_STATUS" =sha256:eeba1b08fe93567f7a7e4541a69592b9c0890814d9793746164116dea49f07eb
  note: Merging #315 put its delivery-confirmation constants directly after SHELL_STATUS, so the section now ends at CONFIRMED_TRANSCRIPT and takes in the comment above that constant, which is about sends. SHELL_STATUS and its own comment are unchanged, and the assertion is unaffected.

## References

- packages/thalamus-console/src/thalamus_console/dispatch.py · standing · cites-as-live
- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/prompt_cache.py · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/server.py · standing · cites-as-live
