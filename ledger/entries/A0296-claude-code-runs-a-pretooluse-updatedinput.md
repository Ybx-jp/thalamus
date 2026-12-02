---
id: A0296-claude-code-runs-a-pretooluse-updatedinput
kind: claim
stated: 2026-12-02T00:05:51-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: d6b0e4b4336bee820636dce736376beb05ce1da55018f28d309318c102e5c7f2
---

## Assertion

In Claude Code, a PreToolUse hook that returns updatedInput replaces the whole tool input before the tool runs, and permission rules are evaluated against the input the hook returned; a hook whose matcher names Monitor receives a Monitor call's own input and its updatedInput applies, and a command hook in a settings file can change a Bash or Monitor call in auto mode without the server review denying it.

## Scope

metric: what a PreToolUse updatedInput does to a Bash or Monitor call
cohort: Claude Code's hooks as its reference documented them on 2026-12-02
condition: interactive terminal and VS Code sessions on a direct API connection for the auto-mode clause; the reference names cases where the denial can still appear, such as a hook having changed an earlier call in the same response

## Grounds

- source: claude-code-hooks-pretooluse-updatedinput · §PreToolUse decision control
- source: claude-code-hooks-match-monitor · §Match Monitor commands

## Warrant

The reference's decision-control table defines updatedInput as replacing the entire input and states that permission rules are evaluated against the returned input; its auto-mode subsection names command hooks in settings among those that change Bash and Monitor calls without the denial; the Monitor section states that a matcher including Monitor gets the Monitor call's input with updatedInput applied, where a Bash matcher's updatedInput has no effect on it.

## Backing

- source: claude-code-hooks-pretooluse-updatedinput · §PreToolUse decision control
  speaker: Anthropic
  quote: […] "Modifies the tool's input parameters before execution. Replaces the entire input object, so include unchanged fields alongside modified ones. Claude Code evaluates permission rules" […]
- source: claude-code-hooks-pretooluse-updatedinput · §PreToolUse `updatedInput` in auto mode
  speaker: Anthropic
  quote: […] "can change Bash, PowerShell, Monitor, Edit, Write, and NotebookEdit calls without this denial." […]
- source: claude-code-hooks-match-monitor · §Match Monitor commands
  speaker: Anthropic
  quote: […] "the hook gets the Monitor call's own input, and `allow` and `updatedInput` apply." […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/concepts.md · standing · cites-as-live
