---
id: A0352-graph-guard-reads-only-the-script-an-interpreter-runs
kind: claim
stated: 2026-12-18T11:41:19-08:00
author: architect
grade: argued
supersedes: A0150-graph-guard-fires-on-client-markers
verbatim_change: the predecessor read every .py file a command named; the guard now reads only one the command runs as a script, so the Scope's metric also names which named files it reads
verbatim_sha: 5bb194ce1676c608dae75a86b3a27dab4aa7ad587e03116daa23a76ac1654250
---

## Assertion

The graph-access guard treats a command as a candidate when a graph-client marker appears on the command line itself, or in a `.py` file that exists on disk when the guard runs and that the command runs as a script: the script argument of a Python interpreter or the file redirected to its stdin, including an interpreter reached through `uv run`, `uvx`, `poetry run`, `pipenv run`, `pdm run`, `hatch run` or `rye run`, or a script in command position. A `.py` path the command hands to any other program, or names inside a heredoc body, is not read. The file is read one level deep and none of its imports are followed.

## Scope

metric: what makes a Bash command a candidate for the graph-access guard, which named files it reads, and how deep the read goes
cohort: every Bash command the guard inspects
condition: candidacy only; what the guard then does with a candidate under a given scope is a separate rule

## Grounds

- code: src/thalamus/harness/hooks/claude-code/graph-guard.sh § "marked" =sha256:fc4aca7cda8699b1ab6dd40ccbe342302718cd93c9ad12da7fcb2f09e240902b

## Warrant

The marked block is the whole of candidacy. It greps the command for the marker set. Otherwise it drops heredoc bodies, splits the command on shell separators, and walks the tokens with a small state machine that marks a `.py` token only in an interpreter's script position or in command position. It greps only such a token, and only when it passes an existence test. It exits without a verdict when neither the command nor a run script matches. So the two surfaces it reads, the positions that make a file one of them, and the single level it reads at are all settled by that block.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- src/thalamus/harness/skills/gremlin-python/SKILL.md · standing · cites-as-live
- src/thalamus/harness/hooks/claude-code/graph-guard.sh · standing · cites-as-live
