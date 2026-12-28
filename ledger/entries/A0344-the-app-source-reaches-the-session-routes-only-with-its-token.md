---
id: A0344-the-app-source-reaches-the-session-routes-only-with-its-token
kind: claim
stated: 2026-12-13T13:21:00-08:00
author: cl-master
grade: argued
supersedes: none
verbatim_sha: 7fc1c75c83f626f733b71d855eca24653d6b97847277f26659c73c47fcfb6a6d
---

## Assertion

The console acts on the app source's calls to /api/sessions and /api/host only when they carry the source's token as a bearer, compared in constant time; without it, or with no token configured, they are answered 401 before anything is read or started.

## Scope

metric: which calls under /api/sessions and /api/host the console acts on
cohort: every request the console hands to app_routes.source_handle
condition: the token is read from --app-source-token-file on each call; these routes are the console's own and a token, not the Origin check, is what guards them

## Grounds

- code: packages/thalamus-console/src/thalamus_console/app_routes.py § "_authorized" =sha256:4103510d5c56c8ab3a227e1339acf3ff147fb2e2b8752087e21f8762830ea669
- code: packages/thalamus-console/src/thalamus_console/app_routes.py § "source_handle" =sha256:6383fbd545063d93c488c45bf345fe8fb9bc01566896a98509da25eb5d2a370f
- code: tests/test_console_app_sessions.py § "test_the_source_reaches_sessions_only_with_its_token" =sha256:1917e24b761115e0f068884600aa4b6e5e9b3b5b5ddeef915c3ed41505b78cf6

## Warrant

source_handle returns 401 as its first step whenever _authorized is false, before the host or any session route; _authorized takes what follows Bearer in the header and is true only for a non-empty token that hmac.compare_digest finds equal. Handler dispatches /api/host and every /api/sessions path to source_handle and to nothing else.

## Backing

none

<!-- APPEND BELOW THIS LINE ONLY -->

## Verdicts

- 2026-12-13T13:52:41-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/app_routes.py § "source_handle" =sha256:6383fbd545063d93c488c45bf345fe8fb9bc01566896a98509da25eb5d2a370f
  artifact: sha256:78de9adf82b563566bef809b5235eb385478fe105307961e95e8968b6246b1cb
  note: propagated from a moved ground

- 2026-12-13T14:00:00-08:00 · corroborated · grade: argued · author: cl-master
  evidence: code: packages/thalamus-console/src/thalamus_console/app_routes.py § "source_handle" =sha256:78de9adf82b563566bef809b5235eb385478fe105307961e95e8968b6246b1cb
  note: source_handle passes a key_prefix to the listing; the 401 for a missing or wrong token is still its first step. The assertion is unaffected.
- 2026-12-27T16:19:03-08:00 · contested · grade: argued · author: propagation
  evidence: code: packages/thalamus-console/src/thalamus_console/app_routes.py § "source_handle" =sha256:78de9adf82b563566bef809b5235eb385478fe105307961e95e8968b6246b1cb
  artifact: sha256:ce5e06a6e95197fda67918fe1367f017f72b86652ae1a3c3b0a2082f8196651d
  note: propagated from a moved ground

- 2026-12-27T16:19:04-08:00 · corroborated · grade: argued · author: architect
  evidence: code: packages/thalamus-console/src/thalamus_console/app_routes.py § "source_handle" =sha256:ce5e06a6e95197fda67918fe1367f017f72b86652ae1a3c3b0a2082f8196651d
  note: source_handle also routes /api/notifications, after the token check, which is still its first step. The assertion is about the other two paths and is unaffected.

## References
- docs/console.md · standing · cites-as-live
- docs/console-apps.md · standing · cites-as-live
