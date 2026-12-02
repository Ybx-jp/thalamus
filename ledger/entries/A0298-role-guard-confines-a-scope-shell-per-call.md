---
id: A0298-role-guard-confines-a-scope-shell-per-call
kind: claim
stated: 2026-12-02T00:05:53-08:00
author: main
grade: measured
supersedes: none
verbatim_sha: 6d426068c878d738b93d4ae59a52f02bfea23a0587b59bbed6f84a177786dbdc
---

## Assertion

For a scope whose manifest declares write_roots or credentials, role-guard.sh answers a Bash or Monitor call with an updatedInput that runs the original command under harness/confine.py, keeping the rest of the input, and blocks the call when that rewrite cannot be built; the scope is resolved per call, so a subagent of another scope is not rewritten.

## Scope

metric: which Bash and Monitor calls the role guard rewrites, and what it does when it cannot
cohort: Claude Code sessions installed by thalamus init
condition: rests on Claude Code running the input a PreToolUse hook returns; a hook that times out does not block the call

## Grounds

- code: src/thalamus/harness/install.py § "HOOK_WIRING" =sha256:6a05db7ccc12a35f760a61b914e393bf5b7f4b4e481748c085d0f64cb8079b27
- code: src/thalamus/harness/hooks/claude-code/role-guard.sh § "verdict" =sha256:e48b5299a49309ebb0481a2b937ea376a651204b93b12683fc589b73e00fde0b
- code: tests/test_confine.py § "TestWhoIsConfined" =sha256:8a5ccc99b55cfa06207775146cd16f76c699b69aa9486b51d379f797ac4ea911
- entry: A0296-claude-code-runs-a-pretooluse-updatedinput · cites-as-live

## Warrant

HOOK_WIRING installs role-guard.sh on PreToolUse with a matcher naming Bash and Monitor. The guard's verdict block asks the resolved scope's manifest for shell_confinement and, when one is declared, prints the hook answer whose updatedInput is the tool input with command replaced by confine.build_command, or prints unconfinable when building fails, which the guard turns into exit 2. Claude Code runs the returned input, Monitor included when the matcher names it (A0296). TestWhoIsConfined shows a subagent naming another scope gets no rewrite and a general-purpose subagent of the confined scope does.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/concepts.md · standing · cites-as-live
