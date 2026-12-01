---
id: A0279-console-reads-the-prompt-suggestion-off-the-pane
kind: claim
stated: 2026-11-29T10:49:56-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: e9567c9febe2f1344d08e78c2d76113c761e8d896cc94420d87ac5f21886c929
---

## Assertion

The console reads a Claude Code session's suggested next prompt off its pane, as the dim text after the prompt glyph in an otherwise empty input, and shows it as the read view composer's placeholder; SEND on an empty composer only places it in the field, and a second SEND submits it, matching Claude Code, where a suggestion is placed with Tab and then submitted with Enter.

## Scope

metric: whether the composer placeholder equals the suggestion the session's prompt input shows, and whether an empty SEND only places it
cohort: Claude Code 2.1.332 sessions in tmux panes, read with `capture-pane -e`
condition: Claude Code only; other harnesses draw no suggestion and get none. Neither the transcript nor the session descriptor carried a suggestion on this box (2026-11-29), which is why the pane is read

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "prompt_suggestion" =sha256:72eb1f84f2e0a5c3173ad9cd0c68862386744ad5cbafe9c8bcc6361678723703
- source: claude-code-prompt-suggestions · §Prompt suggestions

## Warrant

The reference says the prompt input shows a grayed-out example command at the start of a session and a suggested next prompt after Claude responds, placed with Tab or Right arrow and submitted with Enter. Captured on 2.1.332 on 2026-11-29 with `capture-pane -e`: the suggestion is drawn SGR 2 (dim) right after the glyph and a no-break space, an empty input has nothing after them, and typed text is drawn at normal intensity. `prompt_suggestion` returns the text only when everything after the glyph is dim, so a draft is never taken for a suggestion.

## Backing

- source: claude-code-prompt-suggestions · §Prompt suggestions
  speaker: Anthropic
  quote: […] "Claude Code shows a grayed-out example command in the prompt input" […]
- source: claude-code-prompt-suggestions · §Prompt suggestions
  speaker: Anthropic
  quote: […] "to place the suggestion in the prompt input, then `Enter` to submit" […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-11-30T14:29:53-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "prompt_suggestion" =sha256:72eb1f84f2e0a5c3173ad9cd0c68862386744ad5cbafe9c8bcc6361678723703
  artifact: sha256:9c8b6f441dbb6bd46aba692aded4e2811e0566fe17cc2f73dccd20d18463be4b
  note: propagated from a moved ground
- 2026-11-30T14:30:49-08:00 · corroborated · grade: argued · author: main
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "prompt_suggestion" =sha256:4952180a1f2d6b3dce05ab098d59f3631e7f0337ad9c0e2324c00524e1a5d2ed
  note: docstring only: it now says a suggestion longer than its row is clipped with an ellipsis (measured on 2.1.332, cited to A0287) and names take_suggestion for the whole text; the function body and the reading the assertion describes are unchanged

## References

- packages/thalamus-console/src/thalamus_console/server.py · standing · cites-as-live
- docs/console.md · standing · cites-as-live
