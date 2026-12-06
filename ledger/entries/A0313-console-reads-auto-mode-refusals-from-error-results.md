---
id: A0313-console-reads-auto-mode-refusals-from-error-results
kind: claim
stated: 2026-12-06T00:40:45-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 3275851445729db2ef0f273378a0673f0ddef78e8f71ecadbbbc2b9f35b32070
---

## Assertion

Claude Code answers a call its auto mode classifier refused with an error tool_result whose text opens with Permission for this action was denied by the Claude Code auto mode classifier. Reason: followed by the category in square brackets, spelled as the harness spells it, and then instructions to the model; it answers a call the classifier gave no verdict on with an error tool_result opening The server-side auto mode classifier gave no verdict for, which marks the call unreviewed and invites it again. The console reads a refusal as blocked with its category and an unreviewed call as not run, each from an error result that opens with its text.

## Scope

metric: whether every refusal and every no-verdict result in a transcript is read as such, and nothing else is
cohort: Claude Code session transcripts on this box, 45 files carrying either text, read 2026-12-06 on 2.1.337
condition: Claude Code only; neither text is in the vendor's documentation, so this rests on the transcripts alone

## Grounds

- code: packages/thalamus-console/src/thalamus_console/transcript.py § "CLASSIFIER_DENIED" =sha256:004834c323515e0b00cbd494805c4813326a89c6223c667361bd3be485992aa3
- code: packages/thalamus-console/src/thalamus_console/transcript.py § "CLASSIFIER_NO_VERDICT" =sha256:149db9dcd31db53c7d92c345a49adade181c0206e148409630568c9fcaa22f7e
- code: packages/thalamus-console/src/thalamus_console/transcript.py § "classifier_outcome" =sha256:08116d22c2eab221ef699ffe167d26d6721a39028b1c212cf2eaaf229bae99a8

## Warrant

Read 2026-12-06 across ~/.claude/projects: 44 tool_result blocks carried the refusal text with is_error true, a string content opening with it, and categories Destructive or Unwanted Actions (28), Undermining Oversight (15), Unauthorized Access (5), Git Destructive (1) and Sensitive Information Leakage (1); 6 carried the no-verdict text, also is_error true and opening with it. The 6 other blocks containing either text were not errors or did not open with it: command output that quoted it, such as a grep over transcripts. The record's toolUseResult repeats the text prefixed with Error:.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- packages/thalamus-console/src/thalamus_console/transcript.py · standing · cites-as-live
- docs/console.md · standing · cites-as-live
