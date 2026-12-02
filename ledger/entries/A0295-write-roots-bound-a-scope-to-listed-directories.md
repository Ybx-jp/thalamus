---
id: A0295-write-roots-bound-a-scope-to-listed-directories
kind: claim
stated: 2026-12-02T00:05:49-08:00
author: main
grade: argued
supersedes: none
verbatim_sha: 07e82c04bbc1f43ec416ac611e68a30527097cddf46347343bb6e546c2eb7094
---

## Assertion

A write boundary that lists write_roots denies a path unless every spelling of it, as written and with symlinks resolved, sits beneath one of the listed directories, after allow_globs and deny_globs have been applied; a leading tilde and glob characters in a root are expanded, and a root that does not exist grants nothing.

## Scope

metric: which paths WriteBoundary.denies refuses when write_roots is set
cohort: scopes whose manifest sets write_boundary.write_roots
condition: the editing tools only; what binds the shell is the confinement that rewrites its commands

## Grounds

- code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:592e18f832268fa56f0c607f0f8f6b8cb30310bd790026a526e44b57f8ef83ce
- code: src/thalamus/contract/manifest.py § "expand_paths" =sha256:305b89c2fc126ad630e0e5dc588f09bbb6a131a1db718b5c609e366883bf94bb

## Warrant

WriteBoundary.denies returns early on an allow_globs match, then returns the first matching deny_globs pattern, then, when write_roots is non-empty, returns "outside write_roots" unless both the path as given and its realpath are beneath a root in roots(); roots() is expand_paths over write_roots, which expands the tilde, globs an entry that has glob characters, keeps only paths that exist and resolves each one.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/concepts.md · standing · cites-as-live
