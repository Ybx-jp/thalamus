---
id: A0291-deny-repositories-bounds-a-scope-by-place
kind: claim
stated: 2026-12-01T22:30:11-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: ec7a7299c3d6a9c9263afa30f4ae14322be54c870917ebd069ef8a93b41b372b
---

## Assertion

A write boundary that sets deny_repositories denies every path inside a git work tree, and every Bash command that runs a git subcommand which changes a repository, while allow_globs still exempt a path.

## Scope

metric: what deny_repositories denies
cohort: scopes whose manifest sets write_boundary.deny_repositories
condition: the command half matches git subcommands at a command position by word; a shell redirection into a work tree, or a script that runs git itself, is not read and passes

## Grounds

- code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:4a108779fcc25134463585fab9a0f8c1ffdfcad3e79a32d5ffd03be31cb16686
- code: src/thalamus/contract/manifest.py § "repository_root" =sha256:63fabf0c98e04ffaca08fe16b37b3a8d44733d93d097c985b8b0a2ec0e0bcd02

## Warrant

WriteBoundary.denies returns early on an allow_globs match, then after the deny_globs asks repository_root for a work tree containing either spelling of the path, which finds one by a `.git` entry in the path or any ancestor; WriteBoundary.denies_command returns the matched git write subcommand only when deny_repositories is set.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-02T00:30:00-08:00 · refuted · grade: argued · author: main
  evidence: code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:592e18f832268fa56f0c607f0f8f6b8cb30310bd790026a526e44b57f8ef83ce
  note: deny_repositories and denies_command are removed; a place-bounded scope now lists write_roots (A0295) and its shell is confined by the kernel (A0297) rather than matched for git subcommands

## References
