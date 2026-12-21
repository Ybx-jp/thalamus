---
id: A0299-credentials-replace-ambient-ones-for-a-confined-scope
kind: claim
stated: 2026-12-02T00:05:54-08:00
author: main
grade: measured
supersedes: none
verbatim_sha: c12beea8be770db1a58c9225257594629ac5bd2182b42b2fcd7301b949ed8005
---

## Assertion

A confined command runs with every variable named or matched by credentials.strip_env removed, each credentials.env variable set from its token file, the credentials.hide paths unreadable, and ~/.thalamus/credentials unreadable whatever the scope declares.

## Scope

metric: the environment and readable paths of a confined command
cohort: scopes whose manifest sets write_roots or credentials
condition: hides by Landlock read rights, so a path hidden is one the command cannot open; it does not stop a process outside the command from reading it on the command's behalf

## Grounds

- code: src/thalamus/contract/manifest.py § "shell_confinement" =sha256:6104821a22407207743b3e50a5365b01170e1fae881f8eb9883995b0e3f18a0e
- code: src/thalamus/harness/confine.py § "environment" =sha256:6e4bb59c2779f7fd3d9935be99c3d37bd5ff15e8645753ce7a1a205cf91511d4
- code: src/thalamus/harness/confine.py § "grant_beneath" =sha256:56db96ba61f7a8a38a146eac9f63544cfb68a224d5e02a88b0b7b39aa11e52c8
- code: tests/test_confine.py § "TestConfinedCommand" =sha256:9ea48fc39003c843cf96328c54dabb8b21f7e8b60001890873fbd912cd27d2be

## Warrant

shell_confinement adds the credentials root to the scope's hide list and expands token paths; environment drops variables matching strip_env and sets each env variable from its file, raising Unconfinable when a file cannot be read; grant_beneath grants read rights over everything beneath / except the hidden paths, so a hidden path is unreadable. TestConfinedCommand.test_credentials_strip_inject_and_hide asserts the scoped token arrives, a stripped variable is empty, and both a hidden credential file and the token file itself read as denied.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-02T00:45:46-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "shell_confinement" =sha256:6104821a22407207743b3e50a5365b01170e1fae881f8eb9883995b0e3f18a0e
  artifact: sha256:9541f35338b32c55a364ad2d88a33076d6ea6fc7385bf3773b545d5f1a5dcfb1
  note: propagated from a moved ground
- 2026-12-02T01:30:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "shell_confinement" =sha256:9541f35338b32c55a364ad2d88a33076d6ea6fc7385bf3773b545d5f1a5dcfb1
  note: shell_confinement now also carries the docker grant; the credentials root is still added to the hide list and token paths still expanded, so the assertion is unaffected
- 2026-12-02T12:11:04-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/contract/manifest.py § "shell_confinement" =sha256:9541f35338b32c55a364ad2d88a33076d6ea6fc7385bf3773b545d5f1a5dcfb1
  artifact: sha256:e54995f3d18958d388bef699118494413cf11e39f21d2f899e8f76506e9ad7b0
  note: propagated from a moved ground

- 2026-12-02T12:20:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/contract/manifest.py § "shell_confinement" =sha256:e54995f3d18958d388bef699118494413cf11e39f21d2f899e8f76506e9ad7b0
  note: shell_confinement returns one more key, spawn; the credentials fields are resolved as before, so the assertion is unaffected
- 2026-12-20T16:24:34-08:00 · contested · grade: measured · author: propagation
  evidence: code: tests/test_confine.py § "TestConfinedCommand" =sha256:9ea48fc39003c843cf96328c54dabb8b21f7e8b60001890873fbd912cd27d2be
  artifact: sha256:939108234468e1038d2488df09b17abba83bf29e7680ae0b951a8bf586b67df6
  note: propagated from a moved ground
- 2026-12-20T16:30:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: tests/test_confine.py § "TestConfinedCommand" =sha256:939108234468e1038d2488df09b17abba83bf29e7680ae0b951a8bf586b67df6
  note: TestConfinedCommand gained the io_uring and i386-entry socket cases; test_credentials_strip_inject_and_hide is unchanged, so the assertion is unaffected

## References

- docs/concepts.md · standing · cites-as-live
