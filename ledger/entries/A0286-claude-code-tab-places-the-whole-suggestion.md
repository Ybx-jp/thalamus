---
id: A0286-claude-code-tab-places-the-whole-suggestion
kind: claim
stated: 2026-11-30T13:55:04-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 48560ece091a71ac4e9e6fd002c75bfcdbc3db1e16388306f5a360a1407c2a4a
---

## Assertion

In Claude Code, Tab on an empty prompt input places the whole suggested next prompt in the input at normal intensity, wrapped onto indented rows as needed, including when the input draws the suggestion cut short to one row and ending in an ellipsis; Backspace then deletes across those rows until the input is empty and the suggestion is drawn again, while Ctrl-U clears only the row the cursor is on, and Backspace on an empty input changes nothing on screen.

## Scope

metric: the text the prompt input holds after Tab against the suggestion as drawn, and what the input holds after Backspace or Ctrl-U
cohort: Claude Code 2.1.332 interactive sessions in tmux panes narrowed until the suggestion is clipped, probed 2026-11-30
condition: an empty input showing a next-prompt suggestion; a suggestion is drawn on one row and clipped there, never wrapped

## Grounds

- source: claude-code-prompt-suggestions · §Prompt suggestions

## Warrant

The reference makes Tab the act that places the suggestion; what Tab places is the suggestion Claude Code generated, and the ellipsis belongs to how the input draws it in the width it has. Probed on 2.1.332 on 2026-11-30 in a hook-free session: drawn as "Build the app fro…" in a 20-column pane, Tab left "Build the app from plan.md" in the input at normal intensity across two rows; drawn as "Start building …" in 18 columns, Tab left "Start building", "step 1 of", "plan.md" on three rows within 40 ms. Ctrl-U on that input removed only "plan.md"; sixty Backspaces emptied it and the dim suggestion returned, and the surplus Backspaces on the empty input left the screen as it was. Typing the read-back text and pressing Enter recorded it once as the user turn.

## Backing

- source: claude-code-prompt-suggestions · §Prompt suggestions
  speaker: Anthropic
  quote: […] "to place the suggestion in the prompt input, then `Enter` to submit" […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
