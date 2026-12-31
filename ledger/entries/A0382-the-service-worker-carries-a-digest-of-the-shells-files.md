---
id: A0382-the-service-worker-carries-a-digest-of-the-shells-files
kind: claim
stated: 2026-12-31T13:50:53-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 924fc5a3965e6bc7d919903c6ca6d327afa758638930ab88e586f9fc193408e6
---

## Assertion

The console serves its service worker with a digest of the shell's files as its version, so a change to any file the console serves as its own makes a different worker, and the new worker replaces the old one only once every file on its list has been fetched.

## Scope

metric: when a browser is offered a new service worker, and when it takes over
cohort: every request for sw.js, over the files of the server's STATIC table
condition: files are read from disk at each request; frame art and an app's files are outside the table

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "shell_version" =sha256:6642ce190b1bcbfce1463cd2944141fc3b32af1bb0c953257db86c2a2e301d2c
- js: packages/thalamus-console/src/thalamus_console/static/sw.js § "VERSION" =sha256:1ca5216728c31a067fcddff6024ac720df45fc6155896ffea92b8ef2d043457d
- js: packages/thalamus-console/src/thalamus_console/static/sw.js § "install" =sha256:f14fad023258f2e1a1f74556d255fab24330a507291ac7aa9971760832f7df5a
- code: tests/test_console_pwa_shell.py § "test_the_worker_names_the_files_it_was_served_with" =sha256:24a5d9d06359950c645ef0ad5b8cdcf5d46d5a4d7119dd10d2b44ebd3a6ce733
- entry: A0381-the-console-shell-is-served-from-the-workers-cache-and-the-api-never · distinguishes

## Warrant

shell_version hashes the name and bytes of every file STATIC names, and the server's file route replaces the placeholder in VERSION with it when it serves sw.js; the test asks a running server and sees the version change with style.css and stay put otherwise. A browser compares the worker's bytes, so a new version is a new worker. install waits on addAll, which rejects when one file fails, and calls skipWaiting only after it, so a failed install leaves the old worker and its cache serving. A0381 is about what a worker answers from its cache, not when it is replaced.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References

- docs/console.md · standing · cites-as-live
- packages/thalamus-console/src/thalamus_console/server.py · standing · cites-as-live
