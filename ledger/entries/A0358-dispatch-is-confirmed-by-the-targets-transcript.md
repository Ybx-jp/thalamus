---
id: A0358-dispatch-is-confirmed-by-the-targets-transcript
kind: claim
stated: 2026-12-25T12:18:15-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 4a7eb15d34bd9f6c47fce327adeef9fac91d74fbbd8c1919c01748fc476a8b93
---

## Assertion

After sending, dispatch watches every Claude Code target it submitted to until each one's transcript shows the message or a shared wait of CONFIRM_WAIT_S ends, and reports per target: transcript when a prompt record appended since the send contains the message, descriptor when an idle target's status or updatedAt moved and that is all the evidence there is, stale-busy when a target that was busy has no such record and its descriptor stayed still, whatever else its transcript gained, and unconfirmed otherwise.

## Scope

metric: the confirmation recorded for a target against what its session did with the message
cohort: every delivery dispatch performs with the Enter to a Claude Code member of a room
condition: the record shapes and the lag were read on Claude Code 2.1.358, 2026-12-25, from a live session rather than from vendor documentation. A Cursor target is always unconfirmed, and a send without the Enter is not-submitted and not watched. A slash command may be recorded in another form and then is not matched. The match is containment with whitespace folded, so another prompt taken within the wait that contains the text also counts

## Grounds

- code: packages/thalamus-console/src/thalamus_console/dispatch.py § "confirm" =sha256:620907c75dd56a7c7f96ba317a94c996c8bff2a3030e2248d8ac5173fa070283
- code: packages/thalamus-console/src/thalamus_console/dispatch.py § "_Watch" =sha256:4b9042e9fe2948f2446ae1de7567ade9c56c88638a263ed2f4f3417b5924215a
- code: packages/thalamus-console/src/thalamus_console/dispatch.py § "_carries" =sha256:a92b744f9d98015f7926f4b386fb82af31abde26893f90921bd77aeaa63b5974
- code: packages/thalamus-console/src/thalamus_console/dispatch.py § "CONFIRM_WAIT_S" =sha256:fcf257cf58b93196420722880737de4f5f01c515592d0c51df89b60f7e563d31
- code: packages/thalamus-console/src/thalamus_console/dispatch.py § "dispatch" =sha256:54e2586c2193adb32ff60f64cdcc07d143fbe9999563382bc50c81482a54f178
- entry: A0280-console-mirrors-claude-code-prompt-queue · cites-as-live

## Warrant

dispatch opens a watch only for a Claude Code target sent with the Enter, before that target's send, and calls confirm once after the last send. confirm polls until every watch has its transcript record or the one deadline passes; _Watch holds the transcript's size from before the send, reads only what is appended after it, and derives the verdict with the transcript first; _carries admits user prompts, enqueue records and queued_command attachments and refuses tool results, sidechains, meta records and harness-tagged prompts. A0280 is what makes an enqueue record a prompt Claude Code was given and the opening tag the mark of one that is not the operator's. The bound was set against one interactive haiku session on Claude Code 2.1.358 driven through dispatch._send on a private tmux server, polled every 10 ms. Four sends to it idle: a user record within 0.21 s each time, the descriptor already at busy by the first poll. Two sends to it busy: an enqueue record within 0.09 s, and no descriptor movement in the 5 s watched. Control, the same text typed without the Enter: no record and no descriptor movement in 6 s.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- packages/thalamus-console/src/thalamus_console/dispatch.py · standing · cites-as-live
- docs/cli.md · standing · cites-as-live
