---
id: A0363-claude-code-keeps-an-enter-read-with-long-text
kind: claim
stated: 2026-12-25T13:12:10-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: c7ec7fecfc5fdbd85ae0f3ccb4c676d49e173efd18b739ebff8f3ae285c29ccf
---

## Assertion

When typed text of 63 characters or more and the Enter after it reach Claude Code in one read, Claude Code takes the read as a paste: the Enter becomes a newline, the message stays in the prompt input unsubmitted, and a further Enter submits it. A kept message of more than 800 characters is drawn as a pasted-text placeholder.

## Scope

metric: whether the message is submitted, and what the prompt input shows, for text and Enter arriving in one read or apart
cohort: Claude Code 2.1.358 interactive sessions in tmux 3.4 panes, probed 2026-12-24 and 2026-12-25 against a stub API
condition: plain text sent with `send-keys -l`; text read before the Enter arrives submits at the same lengths

## Grounds

- source: claude-code-paste-large-content · §Paste large content

## Warrant

The reference says a paste of more than 800 characters or three lines is collapsed to a placeholder that still sends its full content; it does not say how a read is judged a paste, which was measured. On 2026-12-24 62 characters and a carriage return in one read submitted and 63 did not; at 200, 600 and 1500 characters none of 3 submitted at each length, while the same lengths read before the Enter submitted 3 of 3. On 2026-12-25 text and carriage return sent in one call at 63, 200 and 600 characters stayed in the input as text with an empty row below, and at 1500 and 4000 characters stayed as a pasted-text placeholder; one more Enter submitted each of the five.

## Backing

- source: claude-code-paste-large-content · §Paste large content
  speaker: Anthropic
  quote: […] "Claude Code collapses the input to a placeholder" […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- packages/thalamus-console/src/thalamus_console/server.py · standing · cites-as-live
