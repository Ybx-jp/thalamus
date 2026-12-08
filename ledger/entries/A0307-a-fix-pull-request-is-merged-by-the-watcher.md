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

- 2026-12-03T14:41:35-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_dispatch.py § "_tick_merging" =sha256:024cf9418dfcdba4ced8e1db4053e5ba5e6a9ddec36b36103d5e1b1e01f879f1
  artifact: sha256:b2fa64a00106612246d434bebadcadc2c3720a3cb4da29379bce9f70b9c05d4b
  note: propagated from a moved ground

- 2026-12-03T14:43:00-08:00 · corroborated · grade: argued · author: main
  evidence: code: packages/thalamus-console/src/thalamus_console/board_dispatch.py § "_tick_merging" =sha256:b2fa64a00106612246d434bebadcadc2c3720a3cb4da29379bce9f70b9c05d4b
  note: _tick_merging now reads the check rollup in a second, cut-down view only for a BLOCKED pull request, because the runner keeps the last 4000 characters and a whole rollup outgrew it, so every view failed to parse. Merging only on a mergeable read, the BLOCKED handling and the absence of an auto-merge call are unchanged; the assertion is unaffected.
- 2026-12-07T22:05:32-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_dispatch.py § "_tick_merging" =sha256:b2fa64a00106612246d434bebadcadc2c3720a3cb4da29379bce9f70b9c05d4b
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-07T22:05:32-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/board_dispatch.py § "_tick_held" =sha256:d9048ef6123659dd58ed2c52a4ef09c06be6ea9d9f0f049ba465d1a396b7ed38
  artifact: absent
  note: propagated from a withdrawn ground
- 2026-12-07T22:12:00-08:00 · refuted · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/board_items.py § "do" =sha256:725a1822e4919f7ed8acfd7308e73293864500ca531ecd7f557c8b31c693e349
  note: board_dispatch.py and its watcher are removed: the console runs no fix workflow, opens no pull request and merges nothing. A tap on an item's card is recorded and relayed to the jobs source, which does the work (A0319)

## References
