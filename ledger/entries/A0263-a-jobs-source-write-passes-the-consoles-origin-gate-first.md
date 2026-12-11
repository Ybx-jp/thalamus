---
id: A0263-a-jobs-source-write-passes-the-consoles-origin-gate-first
kind: claim
stated: 2026-11-23T23:08:40-08:00
author: frontend
grade: argued
supersedes: none
verbatim_sha: 24deb944aba7d3b607f68792b247c2d48bb899a2406056df66e826d8d9c50609
---

## Assertion

A POST under /api/jobs/ is forwarded to the jobs source only after the console's Origin check has accepted it, so a write sent from a page on another origin, or from a sandboxed frame whose origin is null, is refused with 403 before anything reaches the source.

## Scope

metric: whether a cross-origin or opaque-origin write can reach the jobs source through the console
cohort: every POST the console receives under /api/jobs/
condition: a request carrying no Origin or Referer is let through, as for every other write here; the check is the console's CSRF defence, not authentication

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "same_origin" =sha256:b3ac4c7e43e4c58dd5c62951f3b499b1ac8e9323be5c19ed2c7b70268011823a
- code: tests/test_console_jobs_source.py § "test_a_write_from_another_page_never_reaches_the_source" =sha256:6a3e97f36de8c983380d5aba7ca7a1e0260187ddf4860d9e72f6af9de5f401a4
- code: tests/test_console_jobs_source.py § "test_a_write_from_a_sandboxed_frame_is_refused" =sha256:7f5ef1ac91343fbb0dfc9fe4dad4cbb1ccec524b58bee4ff0e417485b800d77a

## Warrant

Handler.do_POST answers 403 from its Origin check before reading the body and before any route, and the /api/jobs/ forward is one of the routes after it; a section ground cannot pin a method, so the two tests pin the behaviour over real HTTP: a write from another origin and one from an opaque origin both answer 403 and the fake source records no POST. same_origin returns False for the origin string null, which is what a sandboxed frame sends.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-11-24T21:21:13-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "same_origin" =sha256:b3ac4c7e43e4c58dd5c62951f3b499b1ac8e9323be5c19ed2c7b70268011823a
  artifact: sha256:fccdcf9c4c514f162789245b12fd26c44e480e1504fa829103208977c73906f7
  note: propagated from a moved ground
- 2026-11-24T21:21:34-08:00 · corroborated · grade: argued · author: main
  evidence: code: packages/thalamus-console/src/thalamus_console/server.py § "same_origin" =sha256:fccdcf9c4c514f162789245b12fd26c44e480e1504fa829103208977c73906f7
  note: urlsplit's parse errors now fold into a refusal through _authority instead of raising; do_POST still runs the Origin check before forwarding /api/jobs/, so the assertion is unaffected
- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: code: tests/test_console_jobs_source.py § "test_a_write_from_another_page_never_reaches_the_source" =sha256:6a3e97f36de8c983380d5aba7ca7a1e0260187ddf4860d9e72f6af9de5f401a4
  artifact: sha256:33e80bdc2b4253c623cf3d58daff4f0e166d5b643f1c869c6dba7b12af53c3b9
  note: propagated from a moved ground

- 2026-12-10T00:11:01-08:00 · contested · grade: argued · author: propagation
  evidence: code: tests/test_console_jobs_source.py § "test_a_write_from_a_sandboxed_frame_is_refused" =sha256:7f5ef1ac91343fbb0dfc9fe4dad4cbb1ccec524b58bee4ff0e417485b800d77a
  artifact: sha256:391155f3100d20e510ccfbf452a733797a288dc39a5f61faa607daf3aed24034
  note: propagated from a moved ground
- 2026-12-10T00:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: tests/test_console_jobs_source.py § "test_a_write_from_another_page_never_reaches_the_source" =sha256:33e80bdc2b4253c623cf3d58daff4f0e166d5b643f1c869c6dba7b12af53c3b9
  note: The test now posts to an app's API (apps/x/api/jobs/x/run), since the console forwards only an app's list, files and API; it still sends another page's Origin and asserts 403 with no POST reaching the source. do_POST's Origin check still precedes the /api/jobs/ branch, and the new proxied refusal sits after it. The assertion is unaffected.
- 2026-12-10T00:20:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: tests/test_console_jobs_source.py § "test_a_write_from_a_sandboxed_frame_is_refused" =sha256:391155f3100d20e510ccfbf452a733797a288dc39a5f61faa607daf3aed24034
  note: Path repointed to apps/x/api/rows and the docstring now says an app's frame rather than a widget's; Origin null still answers 403 with no POST reaching the source. The assertion is unaffected.
- 2026-12-10T14:22:03-08:00 · contested · grade: argued · author: propagation
  evidence: code: tests/test_console_jobs_source.py § "test_a_write_from_another_page_never_reaches_the_source" =sha256:33e80bdc2b4253c623cf3d58daff4f0e166d5b643f1c869c6dba7b12af53c3b9
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T14:22:03-08:00 · contested · grade: argued · author: propagation
  evidence: code: tests/test_console_jobs_source.py § "test_a_write_from_a_sandboxed_frame_is_refused" =sha256:391155f3100d20e510ccfbf452a733797a288dc39a5f61faa607daf3aed24034
  artifact: absent
  note: propagated from a withdrawn ground

- 2026-12-10T14:26:00-08:00 · superseded · grade: argued · author: cl-master
  evidence: entry: A0333-an-app-source-write-passes-the-consoles-origin-gate-first · supersedes
  note: The browser proxy is renamed /api/source/ and the two tests moved to tests/test_console_app_source.py with their request paths renamed; the Origin gate and its place before the forward are unchanged. The claim is restated in the new names with its grounds at the new paths, which freshness can watch.

## References
