---
id: A0333-an-app-source-write-passes-the-consoles-origin-gate-first
kind: claim
stated: 2026-12-10T14:24:38-08:00
author: cl-master
grade: argued
supersedes: A0263-a-jobs-source-write-passes-the-consoles-origin-gate-first
verbatim_change: the names only: the browser proxy is /api/source/ rather than /api/jobs/, and the two tests moved to tests/test_console_app_source.py; the Origin gate and its order before the forward are unchanged
verbatim_sha: 091229b21ef2d43bd73f1ac2fadcb1f1914d3836fd51784c5041c99525b0de97
---

## Assertion

A POST under /api/source/ is forwarded to the app source only after the console's Origin check has accepted it, so a write sent from a page on another origin, or from a sandboxed frame whose origin is null, is refused with 403 before anything reaches the source.

## Scope

metric: whether a cross-origin or opaque-origin write can reach the app source through the console
cohort: every POST the console receives under /api/source/
condition: a request carrying no Origin or Referer is let through, as for every other write here; the check is the console's CSRF defence, not authentication

## Grounds

- code: packages/thalamus-console/src/thalamus_console/server.py § "same_origin" =sha256:fccdcf9c4c514f162789245b12fd26c44e480e1504fa829103208977c73906f7
- code: tests/test_console_app_source.py § "test_a_write_from_another_page_never_reaches_the_source" =sha256:98b0a16139ced1927325272dda73551f4e59d2e6de025d3b804c1e94ede25c52
- code: tests/test_console_app_source.py § "test_a_write_from_a_sandboxed_frame_is_refused" =sha256:d4245ad8a755957c4dea499c78b45d5612f725c20767ac93a9ab23088bd26c71

## Warrant

Handler.do_POST answers 403 from its Origin check before reading the body and before any route, and the /api/source/ forward is one of the routes after it; a section ground cannot pin a method, so the two tests pin the behaviour over real HTTP: a write from another origin to an app's API and one from an opaque origin both answer 403 and the fake source records no POST. same_origin returns False for the origin string null, which is what a sandboxed frame sends.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

## References
- docs/console.md · standing · cites-as-live
