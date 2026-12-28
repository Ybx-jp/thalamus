---
id: A0370-claude-code-status-stamp-names-one-wait
kind: claim
stated: 2026-12-27T14:39:58-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 335d036d2bbbc6bbcca1af3586089f0cb66a8db4a06915b27407aadfc3a791ec
---

## Assertion

One Claude Code wait on the operator is named by the session and the moment its status turned to waiting: that moment does not change while the wait lasts, and a prompt that follows it carries a new one, measured with as little as 41 ms of work between them. The check for waiting sessions tells one wait from the next by it.

## Scope

metric: whether the descriptor's status stamp is constant within one wait and different between two
cohort: Claude Code 2.1.358 sessions whose descriptor the console can read
condition: measured for a two-question AskUserQuestion and for two Bash permission prompts from one parallel call; other kinds of wait (a sandbox request, an open dialog) were not measured; a descriptor without `statusUpdatedAt` is read by its `updatedAt`, which was not measured; a prompt answered in the terminal and one answered through the console are the same to the descriptor

## Grounds

- code: packages/thalamus-console/src/thalamus_console/waits.py § "Waits" =sha256:cec1e80b30ad09d5c9f8bc40fbb614c2556a21bc52763310c46148f1c81481ce
- code: packages/thalamus-console/src/thalamus_console/server.py § "attach_blocked" =sha256:72cb4a4e83bccd16ff80e78db8c9a7d7e2b8a1c6d3ca49d913c311748b292cd2
- entry: A0365-console-reads-background-work-after-a-turn-ends · distinguishes
- entry: A0278-console-blocked-means-claude-code-is-waiting-on-a-human · distinguishes

## Warrant

Measured on 2.1.358 on 2026-12-27 in a throwaway tmux session with hooks and MCP off, reading the descriptor every 50 ms. A two-question AskUserQuestion held one stamp from the moment it appeared until it was submitted 22 seconds later, across the answer to its first question. After it came two permission prompts, each with its own stamp, and between them the status was `busy` for 41 ms, which a check every two seconds would not see. `Waits._consider` therefore compares the stamp, not whether the session was seen working in between. `attach_blocked` is what puts the stamp on the row the check reads, as `blocked_since`. A0365 is about how the same function words a finished turn with work still out. A0278 is about what the waiting status means; this entry is about what its stamp identifies.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-27T16:19:03-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/waits.py § "Waits" =sha256:cec1e80b30ad09d5c9f8bc40fbb614c2556a21bc52763310c46148f1c81481ce
  artifact: sha256:1103aed16654ffcd5cb403533dfb5a0f58ce9e548d44031d2d905f602ef578a9
  note: propagated from a moved ground

- 2026-12-27T16:19:04-08:00 · corroborated · grade: argued · author: architect
  evidence: code: packages/thalamus-console/src/thalamus_console/waits.py § "Waits" =sha256:1103aed16654ffcd5cb403533dfb5a0f58ce9e548d44031d2d905f602ef578a9
  note: The comparison of the stamp with the one recorded moved from _consider to tell, which an app source's notification of a wait also goes through. One wait is still told from the next by the stamp alone. The assertion is unaffected.

## References

- packages/thalamus-console/src/thalamus_console/waits.py · standing · cites-as-live
