---
id: A0281-a-job-is-served-its-stored-brief-as-its-whole-context
kind: claim
stated: 2026-11-30T02:55:24-08:00
author: main
grade: measured
supersedes: none
verbatim_sha: 9cc932eb74999ad67be2c57c4827d047bdae52d87b40d4f55b57e47c9b542191
---

## Assertion

With THALAMUS_JOB_BRIEF naming a readable file, the Claude Code session-start hook writes the session's pin-ledger row as for any session and outputs that file's text as the session's whole additionalContext, with only the operator notice beside it when there is one. An unset or unreadable value leaves the hook to its other settings.

## Scope

metric: what the Claude Code session-start hook outputs under THALAMUS_JOB_BRIEF
cohort: startup and clear sessions through src/thalamus/harness/hooks/claude-code/session-start.sh
condition: resumed and compacted sessions output nothing either way, earlier in the script

## Grounds

- code: src/thalamus/harness/hooks/claude-code/session-start.sh § "job_brief" =sha256:4ad310be0dc86c2a3d26b3156774a8603d117b24736848ff00b55848b9c85204

## Warrant

The section reads THALAMUS_JOB_BRIEF and, when it names a readable file, prints an object whose additionalContext is that file's raw text, with a systemMessage only when operator_notice is set, and exits before the interactive priming. The pin-ledger row is written earlier in the script, unconditionally on the session id.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/concepts.md · standing · cites-as-live
- src/thalamus/harness/hooks/claude-code/session-start.sh · standing · cites-as-live
