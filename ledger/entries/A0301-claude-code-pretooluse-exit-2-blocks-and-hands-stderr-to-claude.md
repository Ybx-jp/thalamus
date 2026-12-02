---
id: A0301-claude-code-pretooluse-exit-2-blocks-and-hands-stderr-to-claude
kind: claim
stated: 2026-12-02T01:26:09-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: 250b8cfd784afed18884f409d2d868e783d91a22636d973ede0c20e22bac2f83
---

## Assertion

In Claude Code, a PreToolUse hook that exits 2 blocks the tool call, and Claude receives the hook's stderr as that call's error. A PreToolUse hook whose matcher is Bash alone also runs on the shell commands of Monitor calls, handed over as a Bash call; a matcher that names Monitor as well gets a Monitor call's own input instead.

## Scope

metric: what a PreToolUse hook's exit 2 does to the call and where its stderr goes, and which input a Bash-matched PreToolUse hook gets for a Monitor call
cohort: Claude Code's hooks as its reference documented them on 2026-12-02
condition: the Monitor behaviour from Claude Code v2.1.314, as the reference states; does not cover other harnesses

## Grounds

- source: claude-code-hooks-pretooluse-block · §Exit code 2
- source: claude-code-hooks-pretooluse-block · §Match Monitor commands

## Warrant

The reference's section on exit code 2 says a PreToolUse hook that exits 2 blocks the tool call and that the block's message is the hook's stderr, delivered to Claude as the tool's error. Its section on Monitor says a Bash matcher also runs on Monitor's shell commands and the hook gets a Bash call, while a matcher such as Bash|Monitor gets the Monitor call's own input.

## Backing

- source: claude-code-hooks-pretooluse-block · §Exit code 2
  speaker: Anthropic
  quote: […] "a `PreToolUse` hook blocks the tool call" […]
- source: claude-code-hooks-pretooluse-block · §Exit code 2
  speaker: Anthropic
  quote: "The message that comes with the block is your hook's stderr."
- source: claude-code-hooks-pretooluse-block · §Exit code 2
  speaker: Anthropic
  quote: […] "Claude receives the hook's stderr as the tool's error" […]
- source: claude-code-hooks-pretooluse-block · §Match Monitor commands
  speaker: Anthropic
  quote: […] "with a matcher such as `Bash|Monitor` or `.*`, or with no matcher, the hook gets the Monitor call's own input" […]
- source: claude-code-hooks-pretooluse-block · §Match Monitor commands
  speaker: Anthropic
  quote: […] "the hook gets a Bash call." […]

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- packages/thalamus-console/src/thalamus_console/hooks/claude-code/bash-description.sh · standing · cites-as-live
