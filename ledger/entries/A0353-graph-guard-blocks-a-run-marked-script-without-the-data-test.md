---
id: A0353-graph-guard-blocks-a-run-marked-script-without-the-data-test
kind: claim
stated: 2026-12-18T11:44:54-08:00
author: architect
grade: argued
supersedes: none
verbatim_sha: c8592de5e848cace60c4852677509e028c077142bc00facea7b666763f61a557
---

## Assertion

Outside `main`, the graph-access guard blocks a command whose candidacy came from a script it runs, without applying the test that lets markers carried as data pass. Only a command whose marker is on the command line itself is put through that test: a house entrypoint is struck from the command, and if no interpreter or network client is left the command passes as an entrypoint or a text edit.

## Scope

metric: which candidates the guard puts through the data test, and which it blocks without it
cohort: candidate Bash commands under a non-main scope
condition: after candidacy is decided; what makes a command a candidate is a separate rule

## Grounds

- code: src/thalamus/harness/hooks/claude-code/graph-guard.sh § "residual" =sha256:210c7bb889c20301f265dd2b6c04fa4dbd8c7590b12666f2267521699502a950

## Warrant

The residual section strikes the house entrypoints from the command, then passes the command only when `marked` is `command` and no interpreter or network client is anchored in what remains. A `script` mark fails the first half of that condition, so it never reaches the pass branches and falls through to the block that follows.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- src/thalamus/harness/hooks/claude-code/graph-guard.sh · standing · cites-as-live
