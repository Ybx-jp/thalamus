---
id: A0303-pre-commit-refuses-staged-bytes-naming-this-machine
kind: claim
stated: 2026-12-02T12:08:40-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: 2811c66f3c56e59ad1efb24ddf02494b8105e39ffe72cc7839cf5ce1e72e398e
---

## Assertion

A commit whose staged bytes name this machine is refused before it is made: tools/git-hooks/pre-commit runs the scanner of the published-tree-names-no-real-machine qe case, with that case's runtime identity of the committing box (its addresses, its hostname, its home directory in both the path and the flattened spelling), over every file the commit adds or changes, reading the index rather than the working tree. It is armed in a checkout by setting core.hooksPath to tools/git-hooks.

## Scope

metric: the hook's exit status for a staged file holding this box's home directory, flattened or not, against one holding a placeholder home
cohort: checkouts whose core.hooksPath is tools/git-hooks; a commit made with --no-verify, or in a checkout without the setting, is not covered
condition: a home directory with a placeholder name (op, u, user, ...) names nobody and is not matched; the static address shapes are the case's own

## Grounds

- code: tools/git-hooks/pre-commit § "main" =sha256:673573f733d73fe5b2bfc53f0e6763abb480f92a95dcdbef0942f7a134012fda
- code: tests/test_pre_commit_hook.py § "test_flattened_home_directory_is_refused" =sha256:d8fd66b55098357046a8af218ac60df7d2ba8a91b0a50404ed1d28b662d01536
- code: tests/test_pre_commit_hook.py § "test_only_the_staged_bytes_are_read" =sha256:30cd48e82f3d2a0f4bb88781dcbd84e276c9751a51b4a434f623fd0d356fca90

## Warrant

main reads the staged names with a cached diff and each blob from the index, and passes them to scan_text imported from the case, so the hook and the case share one definition of a leak; the tests run the hook in a scratch repository and see it exit 1 on the home directory in both spellings and on a leak staged and then fixed only in the working tree.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- CLAUDE.md · standing · cites-as-live
- CONTRIBUTING.md · standing · cites-as-live
