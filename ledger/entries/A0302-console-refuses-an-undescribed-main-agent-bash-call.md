---
id: A0302-console-refuses-an-undescribed-main-agent-bash-call
kind: claim
stated: 2026-12-02T01:26:09-08:00
author: main
grade: measured
supersedes: none
verbatim_sha: 73f13eab674398d3c922c293cf6e78b6513d2dc656c962c200f2ea6af2865153
---

## Assertion

The console plugin's PreToolUse hook refuses a Bash call made by a Claude Code session's main agent when the call carries no description, with a reason that asks for the command again with one; it lets through every call of another tool, every call a subagent made, every Cursor call, and any payload it cannot read.

## Scope

metric: which PreToolUse payloads bash-description.sh exits 2 on, and which it exits 0 on
cohort: Claude Code sessions whose settings thalamus init wrote with the console plugin installed
condition: covers the wiring as installed, not a hand-edited settings file; whether the model then writes descriptions is not covered

## Grounds

- code: packages/thalamus-console/src/thalamus_console/hooks/claude-code/bash-description.sh § "verdict" =sha256:cf08c656bc47a04ea55e63b99c7641353df28f8fffdbdfae5a14d85857fd9fe9
- code: packages/thalamus-console/src/thalamus_console/plugin.py § "register_hooks" =sha256:4839c1da3b7aa01e0d081f247de61b057c79b768d7bf1c246840ead272af8d66
- code: tests/test_console_bash_description.py § "test_an_undescribed_bash_call_is_refused_with_its_reason" =sha256:a4df4309ee94f8100dc489f5c8d085e1ebbc265f3825b83428e0e07ea3ce09b2
- code: tests/test_console_bash_description.py § "test_every_other_call_passes_silently" =sha256:ecf7294ddfb028a2edb598fb63fb851b966264736877110a976abc64bdb56d13
- entry: A0301-claude-code-pretooluse-exit-2-blocks-and-hands-stderr-to-claude · cites-as-live
- entry: A0174-claude-code-subagent-hooks-name-the-launchers-transcript · cites-as-live

## Warrant

register_hooks wires the script on PreToolUse with the matcher Bash|Monitor, so a Monitor call reaches it as itself (A0301). The verdict expression passes any tool but Bash, any payload carrying agent_id, which Claude Code adds to a subagent's tool events (A0174), and any payload carrying Cursor's cursor_version or conversation_id; it refuses a Bash call whose description is absent or blank, and a payload jq cannot parse leaves the verdict unset and the script exits 0. The refusal exits 2 with its reason on stderr, which Claude Code delivers to the model as the call's error (A0301). The tests drive each of those payloads through the script and assert the exit code and output.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/phrase.py · standing · cites-as-live
