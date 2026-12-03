---
id: A0307-a-fix-pull-request-is-merged-by-the-watcher
kind: claim
stated: 2026-12-03T10:43:01-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: 756e7d4ce1779bcad672369a4f16c4f65f676cab89b1ec8f067316043e339bf2
---

## Assertion

When the operator taps Merge on a dispatched qe fix, the console pushes the branch and opens the pull request but does not merge it; the board's watcher merges the pull request once GitHub reports it mergeable, and never asks GitHub for auto-merge, so a repository that does not allow auto-merge still lands the fix. A pull request GitHub still blocks after every check has finished, a failed check, a conflict or a refused merge puts the dispatch in needs_you, and that need clears when the pull request is merged by hand.

## Scope

metric: which party runs `gh pr merge` for a qe fix, and when
cohort: qe-finding dispatches in the console's board, merged into a GitHub repository with required status checks
condition: job-branch dispatches land through the jobs source and are not covered

## Grounds

- code: packages/thalamus-console/src/thalamus_console/board_dispatch.py § "_tick_merging" =sha256:024cf9418dfcdba4ced8e1db4053e5ba5e6a9ddec36b36103d5e1b1e01f879f1
- code: packages/thalamus-console/src/thalamus_console/board_dispatch.py § "_tick_held" =sha256:d9048ef6123659dd58ed2c52a4ef09c06be6ea9d9f0f049ba465d1a396b7ed38

## Warrant

`merge` ends at the transition to merging without running `gh pr merge`. `_tick_merging` runs `gh pr merge --merge` only for a mergeStateStatus of CLEAN, UNSTABLE or HAS_HOOKS, reads a BLOCKED pull request's check rollup to tell checks still running from checks failed, and has no `--auto` call. `_tick_held` is the watcher's look at a merge need, and moves it to done only on a MERGED read. Observed on 2026-12-03 with PR #517: a merge requested seconds after the pull request opened was refused while required checks ran, and the `--auto` fallback was refused because the repository does not allow auto-merge.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
