---
id: A0091-write-boundary-enforced-by-role-guard
kind: claim
stated: 2026-09-13T20:16:00-07:00
author: main
grade: measured
supersedes: none
verbatim_sha: f46e8382a0b32897d03d944a39b4b097ef8ffe91448167e7c6106eb2ac16e22a
---

## Assertion

A scope manifest may declare a write_boundary of deny and allow path globs, and this field is enforced by the role-guard PreToolUse hook as a defense-in-depth layer over the manifest's own domain description.

## Scope

metric: what a write_boundary field is and what is stated to enforce it
cohort: every expert manifest that declares one
condition: does not cover the specific denial any one manifest states, only the field's shape and its stated enforcement mechanism

## Grounds

- code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:937332e7ec6a0921e6618ecbaa05ed1f8d346efc86aa92728af2409981b30f85

## Warrant

WriteBoundary's docstring states the field is declared tier-0 and enforced by the role-guard PreToolUse hook as defence in depth, and the class itself defines the deny_globs, allow_globs and denies() matching logic that hook consults, so the section both names the enforcer and implements the matching it enforces.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-09-29T00:31:25-07:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:937332e7ec6a0921e6618ecbaa05ed1f8d346efc86aa92728af2409981b30f85
  artifact: sha256:b82f6077939586cab6ba7c16b16fda29a37cdb5f0d7f0f710e92c7ec7a562728
  note: propagated from a moved ground

- 2026-09-29T00:31:35-07:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:b82f6077939586cab6ba7c16b16fda29a37cdb5f0d7f0f710e92c7ec7a562728
  note: WriteBoundary gained model_config forbidding undeclared fields; the deny and allow globs and their enforcement by role-guard are unchanged, so the assertion is unaffected
- 2026-11-24T21:21:13-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:b82f6077939586cab6ba7c16b16fda29a37cdb5f0d7f0f710e92c7ec7a562728
  artifact: sha256:ab9abc46ee3ae1c2d589ed83b9d32c592c9869853caad6f20d7aa9acac2b1d5b
  note: propagated from a moved ground
- 2026-11-24T21:21:34-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:ab9abc46ee3ae1c2d589ed83b9d32c592c9869853caad6f20d7aa9acac2b1d5b
  note: denies now matches each glob against the path as given and against the file it resolves to; the field and its role-guard enforcement are otherwise unchanged, so the assertion is unaffected
- 2026-12-01T22:29:45-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:ab9abc46ee3ae1c2d589ed83b9d32c592c9869853caad6f20d7aa9acac2b1d5b
  artifact: sha256:4a108779fcc25134463585fab9a0f8c1ffdfcad3e79a32d5ffd03be31cb16686
  note: propagated from a moved ground
- 2026-12-01T22:30:02-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:4a108779fcc25134463585fab9a0f8c1ffdfcad3e79a32d5ffd03be31cb16686
  note: WriteBoundary gained deny_repositories, a place-based deny also matched against Bash git subcommands; deny and allow globs are still declared there and role-guard.sh still enforces the field, so the assertion is unaffected
- 2026-12-02T00:09:44-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:4a108779fcc25134463585fab9a0f8c1ffdfcad3e79a32d5ffd03be31cb16686
  artifact: sha256:592e18f832268fa56f0c607f0f8f6b8cb30310bd790026a526e44b57f8ef83ce
  note: propagated from a moved ground
- 2026-12-02T00:40:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "WriteBoundary" =sha256:592e18f832268fa56f0c607f0f8f6b8cb30310bd790026a526e44b57f8ef83ce
  note: WriteBoundary lost deny_repositories and denies_command and gained write_roots, applied after allow_globs and deny_globs; deny and allow globs are still declared there and role-guard.sh still enforces the field, so the assertion is unaffected

## References

- README.md · standing · cites-as-live
