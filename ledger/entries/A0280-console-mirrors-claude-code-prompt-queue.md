---
id: A0280-console-mirrors-claude-code-prompt-queue
kind: claim
stated: 2026-11-29T17:42:45-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 089dc94256549bd6cb25789584f9965296eed53fcaeb6230d293bc3e5b1c436b
---

## Assertion

The read view shows the operator's prompts that Claude Code is holding while a turn runs by mirroring the session transcript's queue records: Claude Code writes an enqueue record carrying the prompt for every prompt it is given, then a dequeue when a prompt is taken at a turn's end, a remove carrying the prompt with reason absorbed_mid_turn when it is taken mid-turn, and a popAll when the queue is pulled back into the input; a prompt is held between its enqueue and the record that takes it, and one that opens with a cross-session message, task notification or agent message tag is not the operator's.

## Scope

metric: whether the mirror's held prompts equal the prompts Claude Code holds, and whether a held prompt is the operator's
cohort: Claude Code session transcripts on this box, 535 files carrying queue records, read 2026-11-29
condition: Claude Code only; the records are not in the vendor's documentation, so this rests on the transcripts alone. A remove reason other than absorbed_mid_turn was not seen, and a dequeue is taken to pop the oldest entry

## Grounds

- code: packages/thalamus-console/src/thalamus_console/transcript.py § "mirror_queue" =sha256:95a075bc9fb0c0fdb6b5ae60c6422961a5aaef0589a820128e0cac41ce025d01
- code: packages/thalamus-console/src/thalamus_console/transcript.py § "HARNESS_PROMPT_TAGS" =sha256:1d5cc7b635f950d666dd8f62258c711863b9c896dbac6449f0d495fdc09dc159

## Warrant

Read across every transcript under ~/.claude/projects on 2026-11-29: 1157 enqueue, 884 dequeue, 270 remove and 1 popAll records. Every remove carried reason absorbed_mid_turn and was followed by a queued_command attachment (250) or a data-flow record (20). A dequeue was followed by a plain user turn in 780 of 884 cases. An enqueue was written for prompts that were taken at once too (an idle session's enqueue is dequeued within milliseconds, as a headless claude -p prompt shows), so an enqueue alone does not mean a prompt is held: only one not yet taken is. Of the enqueued contents in the first 2000 files, 532 were plain text and 680 opened with a cross-session-message, task-notification or agent-message tag; the enqueue record carries no origin, so the tag is the only mark. The designer measured one held prompt on 2.1.332 in transcript eb93816e: enqueue at 07:28:01.184, remove absorbed_mid_turn at 07:28:09.075 right after the next tool result, then the queued_command attachment stamped with the enqueue time.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- packages/thalamus-console/src/thalamus_console/transcript.py · standing · cites-as-live
- docs/console.md · standing · cites-as-live
