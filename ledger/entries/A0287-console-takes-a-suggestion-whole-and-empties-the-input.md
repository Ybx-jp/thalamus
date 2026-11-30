---
id: A0287-console-takes-a-suggestion-whole-and-empties-the-input
kind: claim
stated: 2026-11-30T14:16:27-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: fb013ce10db98e052f52031cfff9153e70894e529eb66142abde533351bba86e
---

## Assertion

When the operator presses SEND on an empty read-view composer, the console presses Tab in the Claude Code pane, reads the whole suggestion back out of the pane's input, deletes it from that input with Backspace, and hands the text to the composer; it sends no key when the input shows no suggestion, and hands back no text when Tab placed nothing or the input did not empty.

## Scope

metric: the tmux keys `/api/suggestion` sends, and the text it returns, for a pane showing a suggestion
cohort: Claude Code windows, as `/api/read` decides it before offering a suggestion
condition: the text then goes through the composer and `/api/send` like anything typed

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "take_suggestion" =sha256:728f68bf1d92d20eb4148f5732d47bf2278994feeee669447e016b3872fa0be3
- entry: A0286-claude-code-tab-places-the-whole-suggestion · cites-as-live

## Warrant

take_suggestion refuses unless prompt_suggestion finds a suggestion, sends Tab, polls prompt_input until the input holds text, sends that text's length plus a margin of Backspaces, and returns the text only once prompt_input reads the input empty. Tab places the whole suggestion where the pane drew it clipped, and Backspace empties the input across its wrapped rows (A0286), so the composer gets the whole suggestion and the session's input holds nothing that a later send could double.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- packages/thalamus-console/src/thalamus_console/server.py · standing · cites-as-live
- docs/console.md · standing · cites-as-live
