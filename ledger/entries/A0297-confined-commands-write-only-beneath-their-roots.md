---
id: A0297-confined-commands-write-only-beneath-their-roots
kind: claim
stated: 2026-12-02T00:05:52-08:00
author: main
grade: measured
supersedes: none
verbatim_sha: 6776c4c12138c92b0740ba0a56bd01d7deeec3eadf34cea6c999ef2360dbeefd
---

## Assertion

A command run under harness/confine.py with write roots can write only beneath those roots, /dev and a scope-private cache, for itself and every process it starts; it cannot open a Unix stream socket; and when the kernel cannot apply the confinement, or a declared token file cannot be read, the command is not run.

## Scope

metric: what a confined command, and the processes it starts, may write and connect to
cohort: Linux kernels with Landlock, on x86_64 and aarch64
condition: does not bound TCP, timestamp changes (utimensat is not a Landlock right), or what a process outside the command does on its behalf over a channel other than a Unix stream socket

## Grounds

- code: src/thalamus/harness/confine.py § "confine" =sha256:a37ad484a5d68cfb05a2e9692b1c159241ed0ddd773512ae1207491d80846b9e
- code: src/thalamus/harness/confine.py § "apply_landlock" =sha256:a55c5167f73493404093cf89425bb1cb1cd97765adf9e56be7d88f6e0a2e4cb5
- code: src/thalamus/harness/confine.py § "refuse_unix_streams" =sha256:161f0bb53793b9cfc1778e43f47524b948b7c334a6ed164ff7fee8de867a10c4
- code: src/thalamus/harness/confine.py § "main" =sha256:a37e7a849587f3326fc9611ec0b0db8a95988a83e0da0459ff7dc317297be0a0
- code: tests/test_confine.py § "TestConfinedCommand" =sha256:9ea48fc39003c843cf96328c54dabb8b21f7e8b60001890873fbd912cd27d2be

## Warrant

confine grants write rights beneath the roots, /dev and the scope cache and calls apply_landlock, which restricts the process after setting no_new_privs, so every child inherits the ruleset; it installs refuse_unix_streams, a seccomp filter returning EACCES for socket(AF_UNIX) of stream or seqpacket type; main turns an Unconfinable into exit 126 before exec. TestConfinedCommand runs each case through the guard's rewritten command and asserts the write outside the roots, a write by a script the command started, and a Unix socket connect all fail, against the same command unconfined as the control; with the Landlock and seccomp calls removed those cases fail.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-02T00:45:46-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/confine.py § "confine" =sha256:a37ad484a5d68cfb05a2e9692b1c159241ed0ddd773512ae1207491d80846b9e
  artifact: sha256:d1e915560416dfa8f48e39f0504156eb642562ab392f427120c299cbd78fc837
  note: propagated from a moved ground
- 2026-12-02T01:30:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/harness/confine.py § "confine" =sha256:d1e915560416dfa8f48e39f0504156eb642562ab392f427120c299cbd78fc837
  note: confine now starts the docker gate before confining when the spec grants docker; write roots, /dev and the scope cache are still the only write grants and the Unix-socket refusal still follows, so the assertion is unaffected
- 2026-12-02T01:48:49-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/confine.py § "main" =sha256:a37e7a849587f3326fc9611ec0b0db8a95988a83e0da0459ff7dc317297be0a0
  artifact: sha256:e506052f428f3fbe0b763cfaf8fabfb1cfffa73b861338f4d8a295573883fdde
  note: propagated from a moved ground
- 2026-12-02T02:00:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/harness/confine.py § "main" =sha256:e506052f428f3fbe0b763cfaf8fabfb1cfffa73b861338f4d8a295573883fdde
  note: main now reads its spec from a file named in argv and removes it, rather than from argv itself; it still turns an Unconfinable into exit 126 before exec and now also refuses with 126 when the spec is unreadable, so the assertion is unaffected
- 2026-12-02T12:11:04-08:00 · contested · grade: measured · author: propagation
  evidence: code: src/thalamus/harness/confine.py § "confine" =sha256:d1e915560416dfa8f48e39f0504156eb642562ab392f427120c299cbd78fc837
  artifact: sha256:70dd601248d3f406a88dda581488cca84134d2c8b2208c29f208dd2106048e83
  note: propagated from a moved ground

- 2026-12-02T12:20:00-08:00 · corroborated · grade: measured · author: main
  evidence: code: src/thalamus/harness/confine.py § "confine" =sha256:70dd601248d3f406a88dda581488cca84134d2c8b2208c29f208dd2106048e83
  note: confine now starts the spawn broker for a scope granted spawn before applying Landlock and the Unix-socket refusal, as it does the docker gate; the confinement, the refusal and the refusal to run unconfined are unchanged, so the assertion is unaffected

## References

- docs/concepts.md · standing · cites-as-live
