---
id: A0362-console-send-checks-the-text-left-the-claude-code-input
kind: claim
stated: 2026-12-25T13:12:03-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: 1de7d397da2ea46b5a49c76ee643d16b66c2731274662c1aa904d114efea6dad
---

## Assertion

When the console sends a message to a Claude Code window, it waits a settle between the typed text and the Enter, reads the pane's input back, and presses Enter a second time only when the input as last drawn still shows the end of that message or a placeholder for pasted text or a picture; a pane that shows no input gets one Enter, and a message the input still shows after the second Enter is reported as not submitted.

## Scope

metric: the Enter keys `/api/send` sends after a message, and the reply it gives
cohort: Claude Code windows of the console's tmux session; a codex window gets its own settle and no read-back, and a shell or Cursor window gets neither
condition: a message or an attachment sent with submit on; dispatch and app sessions type through other paths

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "submit_prompt" =sha256:d600ae1c223b5675cce94455ffb2df23652b739ec900fc753de10358b85fbde2
- code: packages/thalamus-console/src/thalamus_console/server.py § "CLAUDE_COMPOSER_SETTLE_S" =sha256:bae3ab2f443c38ec8579fb1164a93196d77b1dfa02a587a70d56a2f93001b4f7
- code: packages/thalamus-console/src/thalamus_console/server.py § "input_box" =sha256:4eaca7ba70c3d210fb93616d3fce6f8c397306e1f3805d2e7960cf46f7b0a0f2
- entry: A0363-claude-code-keeps-an-enter-read-with-long-text · cites-as-live

## Warrant

submit_prompt sleeps CLAUDE_COMPOSER_SETTLE_S, sends Enter, and polls input_box until the input no longer holds the end of the text; only a poll that ends with the text still there sends the second Enter, and the same poll after it decides the return value that the route turns into a refusal. input_box answers None unless a rule is drawn both above and below the text, which a permission prompt, a picker and the transcript's copy of a message do not have. Driven on 2026-12-25 against Claude Code 2.1.358 on a private tmux socket with a stub API, at 200 and 1500 characters, the process stopped for 0.15, 0.5 or 0.9 s at a time: 36 of 36 messages were submitted once each, against 2 of 36 with the Enter sent straight after the text. With the process stopped nine tenths of the time, 7 of 12 submitted messages were still reported as not submitted, because the pane took longer than the poll to redraw: the check reads what is drawn, so on such a pane the second Enter can also follow a message that did submit. An input that never shows the text within the poll gets one Enter and is reported as sent. Which windows take this path, and the 409 the refusal becomes, are decided in the `/api/send` route, which sits inside `Handler` and is not pinned here because that section is the whole request handler. A permission prompt, a model picker, a slash command, a shell-mode line and a picture each got one Enter.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/server.py · standing · cites-as-live
