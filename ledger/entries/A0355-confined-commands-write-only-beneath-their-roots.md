---
id: A0355-confined-commands-write-only-beneath-their-roots
kind: claim
stated: 2026-12-20T16:24:36-08:00
author: main
grade: measured
supersedes: A0297-confined-commands-write-only-beneath-their-roots
verbatim_change: the Assertion names io_uring and other architectures' system call entries as refused routes to a Unix stream socket, and the Scope adds inherited Unix socket descriptors as unbounded and that a 32-bit binary cannot make system calls under the confinement
verbatim_sha: 109810dff0e5dafd9926df9d9e8c74a716662c1d956bf26f911b8c8fa6feb359
---

## Assertion

A command run under harness/confine.py with write roots can write only beneath those roots, /dev and a scope-private cache, for itself and every process it starts; it cannot open a Unix stream socket, through the socket call, through io_uring, or through another architecture's system call entry; and when the kernel cannot apply the confinement, or a declared token file cannot be read, the command is not run.

## Scope

metric: what a confined command, and the processes it starts, may write and connect to
cohort: Linux kernels with Landlock, on x86_64 and aarch64
condition: does not bound TCP, timestamp changes (utimensat is not a Landlock right), a Unix socket descriptor the command inherits, or what a process outside the command does on its behalf over a channel other than a Unix stream socket; a 32-bit binary cannot make system calls under it

## Grounds

- code: src/thalamus/harness/confine.py § "confine" =sha256:70dd601248d3f406a88dda581488cca84134d2c8b2208c29f208dd2106048e83
- code: src/thalamus/harness/confine.py § "apply_landlock" =sha256:a55c5167f73493404093cf89425bb1cb1cd97765adf9e56be7d88f6e0a2e4cb5
- code: src/thalamus/harness/confine.py § "refuse_unix_streams" =sha256:89d8d985b1a50c31cc4d17fa50fd78311f2b303c24f9f43379ff89383817ac28
- code: src/thalamus/harness/confine.py § "main" =sha256:e506052f428f3fbe0b763cfaf8fabfb1cfffa73b861338f4d8a295573883fdde
- code: tests/test_confine.py § "TestConfinedCommand" =sha256:939108234468e1038d2488df09b17abba83bf29e7680ae0b951a8bf586b67df6
- entry: A0299-credentials-replace-ambient-ones-for-a-confined-scope · distinguishes

## Warrant

confine grants write rights beneath the roots, /dev and the scope cache and calls apply_landlock, which restricts the process after setting no_new_privs, so every child inherits the ruleset; it installs refuse_unix_streams, a seccomp filter returning EACCES for socket(AF_UNIX) of stream or seqpacket type, for io_uring_setup, io_uring_enter and io_uring_register, whose IORING_OP_SOCKET creates a socket without the socket call, and for every call whose audit arch is not the native one or whose number carries the x32 bit, since those reach a socket call under a number the filter does not read; main turns an Unconfinable into exit 126 before exec. TestConfinedCommand runs each case through the guard's rewritten command and asserts the write outside the roots, a write by a script the command started, a Unix socket connect, an io_uring_setup and a socket opened through the i386 entry (int 0x80) all fail, against the same command unconfined as the control; with the Landlock and seccomp calls removed those cases fail, and with the filter as A0297 pinned it the io_uring and i386 cases fail. A0299 rests on the same test class and is a different claim: what a confined command may read and which credentials it carries, where this one is what it may write and connect to.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/concepts.md · standing · cites-as-live
